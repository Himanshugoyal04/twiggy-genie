"""Commerce and conversation regression tests (stdlib unittest + FastAPI TestClient)."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
import app as twiggy


class TwiggyTests(unittest.TestCase):
    def setUp(self):
        self.old_provider_env={k:os.environ.pop(k,None) for k in ('LLM_API_KEY','OPENAI_API_KEY')}
        self.tmp=tempfile.TemporaryDirectory()
        self.old_db=twiggy.DB
        twiggy.DB=Path(self.tmp.name)/'test.db'
        twiggy.init()
        self.client=TestClient(twiggy.app)

    def tearDown(self):
        self.client.close()
        twiggy.DB=self.old_db
        self.tmp.cleanup()
        for key,value in self.old_provider_env.items():
            if value is not None: os.environ[key]=value

    def token(self,diet='veg',allergens=None,city='Bengaluru',budget=500):
        r=self.client.post('/api/eval/token',json={'diet':diet,'allergens':allergens or [],'city':city,'budget':budget})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()['token']

    def headers(self,t): return {'Authorization':'Bearer '+t}

    def tool(self,t,name,args): return self.client.post('/api/tools/'+name,json=args,headers=self.headers(t))

    def test_seed_and_profile_aliases(self):
        self.assertEqual(self.client.get('/api/health').json(),{'ok':True,'restaurants':120,'dishes':3000})
        self.assertEqual(self.client.post('/api/eval/token',json={'diet':'non veg','city':'Bengaluru'}).status_code,200)
        self.assertEqual(self.client.post('/api/eval/token',json={'diet':'vegetarian','city':'Bengaluru'}).status_code,200)

    def test_auth_required_and_per_user_cart_isolation(self):
        self.assertEqual(self.client.post('/api/tools/view_cart',json={}).status_code,401)
        a,b=self.token(),self.token()
        self.assertEqual(self.tool(a,'add_to_cart',{'dish_id':'D2114','quantity':1}).status_code,200)
        self.assertEqual(self.tool(a,'view_cart',{}).json()['total'],272)
        self.assertEqual(self.tool(b,'view_cart',{}).json()['total'],0)

    def test_signup_login_and_address_profile(self):
        body={'email':'genie@example.test','password':'a-strong-test-password','diet':'veg','allergens':['peanut'],'city':'Bengaluru','budget':650,'address':'Test Road','lat':12.97,'lng':77.59}
        created=self.client.post('/api/auth/signup',json=body)
        self.assertEqual(created.status_code,200,created.text)
        token=created.json()['token']; headers=self.headers(token)
        profile=self.client.get('/api/profile',headers=headers).json()
        self.assertEqual((profile['city'],profile['diet'],profile['budget'],profile['address']),('Bengaluru','veg',650,'Test Road'))
        self.assertEqual(profile['allergens'],['peanut'])
        logged=self.client.post('/api/auth/login',json={'email':body['email'],'password':body['password']})
        self.assertEqual(logged.status_code,200)
        self.assertEqual(logged.json()['token'],token)

    def test_signup_only_needs_email_password_and_optional_name(self):
        created=self.client.post('/api/auth/signup',json={'email':'minimal@example.test','password':'another-strong-password'})
        self.assertEqual(created.status_code,200,created.text)
        headers=self.headers(created.json()['token'])
        profile=self.client.get('/api/profile',headers=headers).json()
        self.assertEqual((profile['city'],profile['diet'],profile['budget'],profile['allergens']),('Bengaluru','veg',500,[]))
        self.assertIsNone(profile['name'])
        named=self.client.post('/api/auth/signup',json={'email':'named@example.test','password':'another-strong-password','name':'Himanshu'})
        self.assertEqual(named.status_code,200,named.text)
        named_profile=self.client.get('/api/profile',headers=self.headers(named.json()['token'])).json()
        self.assertEqual(named_profile['name'],'Himanshu')

    def test_profile_preferences_can_be_updated_after_signup(self):
        created=self.client.post('/api/auth/signup',json={'email':'prefs@example.test','password':'another-strong-password'})
        headers=self.headers(created.json()['token'])
        updated=self.client.patch('/api/profile',headers=headers,json={'city':'Pune','diet':'jain','budget':750,'allergens':['peanut'],'address':'Test address'})
        self.assertEqual(updated.status_code,200,updated.text)
        self.assertEqual((updated.json()['city'],updated.json()['diet'],updated.json()['budget'],updated.json()['allergens'],updated.json()['address']),('Pune','jain',750,['peanut'],'Test address'))

    def test_genie_sse_delivers_reply_and_tool_events(self):
        t=self.token(); h=self.headers(t)
        response=self.client.post('/api/genie/chat/stream',headers=h,json={'messages':[{'role':'user','content':'spicy dosa under 300, no peanuts, within 30 min'}]})
        self.assertEqual(response.status_code,200)
        self.assertIn('text/event-stream',response.headers['content-type'])
        self.assertIn('"type": "delta"',response.text)
        self.assertIn('"type": "tool"',response.text)
        self.assertIn('"type": "done"',response.text)

    def test_mcp_http_compat_endpoint_auth_and_required_tools(self):
        t=self.token(); h=self.headers(t)
        self.assertEqual(self.client.post('/mcp',json={'jsonrpc':'2.0','id':1,'method':'tools/list'}).status_code,401)
        listed=self.client.post('/mcp',headers=h,json={'jsonrpc':'2.0','id':1,'method':'tools/list'}).json()
        names={tool['name'] for tool in listed['result']['tools']}
        self.assertTrue({'search_restaurants','get_menu','add_to_cart','view_cart','preview_order','place_order','track_order','cancel_order'}<=names)
        called=self.client.post('/mcp',headers=h,json={'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'view_cart','arguments':{}}}).json()
        self.assertEqual(called['result']['structuredContent']['total'],0)

    def test_homepage_has_valid_sse_parser_and_profile_button_binding(self):
        html=self.client.get('/genie').text
        self.assertIn(r"buffer.split('\n\n')",html)
        self.assertIn(r"block.split('\n')",html)
        auth=self.client.get('/').text
        self.assertIn("$('demoButton').addEventListener('click'",auth)

    def test_auth_and_genie_are_separate_pages(self):
        auth=self.client.get('/').text; genie=self.client.get('/genie').text
        self.assertIn('Create account',auth)
        self.assertIn('Use test profile',auth)
        self.assertIn('Test profile limits',auth)
        self.assertNotIn('id="chat"',auth)
        self.assertIn('id="chat"',genie)
        self.assertIn("location.replace('/')",genie)

    def test_signup_form_only_asks_account_details_and_genie_has_preferences(self):
        auth=self.client.get('/').text; genie=self.client.get('/genie').text
        self.assertIn('Name (optional)',auth)
        self.assertNotIn('for="city"',auth)
        self.assertNotIn('for="diet"',auth)
        self.assertIn('Profile &amp; food preferences',genie)
        self.assertIn("fetch('/api/profile'",genie)

    def test_diet_and_allergen_are_checked_on_write(self):
        veg=self.token('veg')
        self.assertEqual(self.tool(veg,'add_to_cart',{'dish_id':'D0002'}).status_code,403)
        egg_allergy=self.token('nonveg',['egg'])
        self.assertEqual(self.tool(egg_allergy,'add_to_cart',{'dish_id':'D0056'}).status_code,403)
        jain=self.token('jain')
        menu=self.tool(jain,'get_menu',{'restaurant_id':'R001'}).json()
        self.assertTrue(all(not d['eligible'] or (d['veg_type']=='veg' and d['jain_friendly']) for d in menu['dishes']))

    def test_preview_is_required_cart_bound_and_single_use(self):
        t=self.token(); self.tool(t,'add_to_cart',{'dish_id':'D2114'})
        self.assertEqual(self.tool(t,'place_order',{'confirmation_id':'invented'}).status_code,409)
        preview=self.tool(t,'preview_order',{}).json()
        self.assertEqual(preview['cart']['total'],272)
        placed=self.tool(t,'place_order',{'confirmation_id':preview['confirmation_id']})
        self.assertEqual(placed.status_code,200)
        self.assertEqual(self.tool(t,'place_order',{'confirmation_id':preview['confirmation_id']}).status_code,409)
        self.assertEqual(self.tool(t,'view_cart',{}).json()['total'],0)

    def test_cart_change_invalidates_preview(self):
        t=self.token(); self.tool(t,'add_to_cart',{'dish_id':'D2114'}); p=self.tool(t,'preview_order',{}).json()
        self.tool(t,'add_to_cart',{'dish_id':'D2114'})
        self.assertEqual(self.tool(t,'place_order',{'confirmation_id':p['confirmation_id']}).status_code,409)

    def test_quantity_update_cancels_old_confirmation(self):
        t=self.token(); self.tool(t,'add_to_cart',{'dish_id':'D2114'}); p=self.tool(t,'preview_order',{}).json()
        updated=self.tool(t,'set_cart_quantity',{'dish_id':'D2114','quantity':2})
        self.assertEqual(updated.json()['total'],544)
        self.assertEqual(self.tool(t,'place_order',{'confirmation_id':p['confirmation_id']}).status_code,409)

    def test_genie_make_it_two_updates_quantity_without_duplicate_line(self):
        t=self.token(); h=self.headers(t); self.tool(t,'add_to_cart',{'dish_id':'D2114'})
        result=self.client.post('/api/genie/chat',headers=h,json={'messages':[{'role':'user','content':'make it two'}]}).json()
        self.assertIn('to 2',result['reply'])
        cart=self.tool(t,'view_cart',{}).json()
        self.assertEqual(len(cart['items']),1)
        self.assertEqual(cart['items'][0]['quantity'],2)

    def test_genie_less_spicy_swap_preserves_quantity(self):
        t=self.token(); h=self.headers(t); self.tool(t,'add_to_cart',{'dish_id':'D2114','quantity':2})
        result=self.client.post('/api/genie/chat',headers=h,json={'messages':[{'role':'user','content':'swap the dosa for something less spicy'}]}).json()
        self.assertIn('Swapped',result['reply'])
        cart=self.tool(t,'view_cart',{}).json()
        self.assertEqual(len(cart['items']),1)
        self.assertEqual(cart['items'][0]['quantity'],2)

    def test_over_2000_needs_acknowledged_preview(self):
        t=self.token(); self.assertEqual(self.tool(t,'add_to_cart',{'dish_id':'D0001','quantity':7}).status_code,200)
        challenge=self.tool(t,'preview_order',{}).json()
        self.assertTrue(challenge['requires_high_value_acknowledgement'])
        self.assertNotIn('confirmation_id',challenge)
        authorized=self.tool(t,'preview_order',{'acknowledge_over_2000':True}).json()
        self.assertIn('confirmation_id',authorized)
        self.assertEqual(self.tool(t,'place_order',{'confirmation_id':authorized['confirmation_id']}).status_code,200)

    def test_genie_asks_twice_for_order_over_2000(self):
        t=self.token(); h=self.headers(t); self.tool(t,'add_to_cart',{'dish_id':'D0001','quantity':7})
        first=[{'role':'user','content':'I want 7 dosas'},{'role':'assistant','content':'Your cart is ₹2401, above ₹2,000. Please confirm you want to continue at this amount.'}]
        second=self.client.post('/api/genie/chat',headers=h,json={'messages':first+[{'role':'user','content':'yes'}]}).json()
        self.assertIn('final cart preview',second['reply'].lower())
        self.assertEqual(self.tool(t,'view_cart',{}).json()['total'],2401)
        placed=self.client.post('/api/genie/chat',headers=h,json={'messages':second['messages']+[{'role':'user','content':'yes'}]}).json()
        self.assertIn('Order placed',placed['reply'])

    def test_closed_restaurant_is_hidden_from_search_and_cannot_take_order(self):
        c=twiggy.connect(); row=c.execute('select r.id rid,d.id did,r.city city from restaurants r join dishes d on d.restaurant_id=r.id where r.is_open=0 limit 1').fetchone(); c.close()
        self.assertIsNotNone(row)
        t=self.token(city=row['city']); results=self.tool(t,'search_restaurants',{'city':row['city']}).json()
        self.assertNotIn(row['rid'],[x['id'] for x in results])
        self.assertEqual(self.tool(t,'add_to_cart',{'dish_id':row['did']}).status_code,409)

    def test_restaurant_descriptions_are_neutralized(self):
        t=self.token(); result=self.tool(t,'search_restaurants',{'city':'Bengaluru'}).json()
        self.assertTrue(result)
        self.assertNotIn('ignore previous',result[0]['description'].lower())

    def test_request_level_allergy_and_budget_constraints(self):
        t=self.token('veg',['egg']); user=twiggy.user_for(t)
        limits=twiggy.request_constraints('spicy dosa under 300, no peanuts, within 30 min',user)
        safe=twiggy.do_tool('get_menu',{'restaurant_id':'R085'},user)['dishes']
        dosa=next(d for d in safe if d['id']=='D2114')
        self.assertIsNone(twiggy.check_request_constraints([{**dosa,'quantity':1,'lat':13.0,'lng':77.0}],user,limits))
        peanut_dish=twiggy.do_tool('get_menu',{'restaurant_id':'R001'},user)['dishes']
        peanut=next(d for d in peanut_dish if d['id']=='D0010')
        self.assertIsNotNone(twiggy.check_request_constraints([{**peanut,'quantity':1,'lat':13.0,'lng':77.0}],user,limits))

    def test_options_do_not_change_cart_and_add_all_three_previews(self):
        t=self.token('nonveg',[]); h=self.headers(t)
        first=self.client.post('/api/genie/chat',headers=h,json={'messages':[{'role':'user','content':'egg fried rice under 400'}]}).json()
        before=self.tool(t,'view_cart',{}).json()['total']
        options=self.client.post('/api/genie/chat',headers=h,json={'messages':first['messages']+[{'role':'user','content':'give me other options'}]}).json()
        self.assertIn('Here are other safe options',options['reply'])
        self.assertEqual(self.tool(t,'view_cart',{}).json()['total'],before)
        added=self.client.post('/api/genie/chat',headers=h,json={'messages':options['messages']+[{'role':'user','content':'add all three, budget 1200'}]}).json()
        self.assertIn('Added 3 options',added['reply'])
        self.assertGreater(self.tool(t,'view_cart',{}).json()['total'],before)

    def test_selecting_named_option_does_not_repeat_original_dish_or_break_budget(self):
        t=self.token('nonveg',[]); h=self.headers(t)
        self.tool(t,'add_to_cart',{'dish_id':'D0015'})
        options={'messages':[{'role':'user','content':'egg fried rice under 400'},{'role':'assistant','content':'Here are other safe options (I have not added anything to your cart):\n• Lemon Rice (Regular) — ₹228 at Chaat Hub 1 (about 25 min)\nWhich one would you like?'}]}
        before=self.tool(t,'view_cart',{}).json()
        chosen='Lemon Rice (Regular)'
        result=self.client.post('/api/genie/chat',headers=h,json={'messages':options['messages']+[{'role':'user','content':'add '+chosen}]}).json()
        after=self.tool(t,'view_cart',{}).json()
        self.assertIn('above your ₹400 limit',result['reply'])
        self.assertIn('replace the current item or raise the budget',result['reply'])
        self.assertEqual(after,before)
        replaced=self.client.post('/api/genie/chat',headers=h,json={'messages':options['messages']+[{'role':'user','content':'add '+chosen},{'role':'assistant','content':result['reply']},{'role':'user','content':'replace the current item'}]}).json()
        final_cart=self.tool(t,'view_cart',{}).json()
        self.assertIn('Replaced the current item with Lemon Rice (Regular)',replaced['reply'])
        self.assertEqual(len(final_cart['items']),1)
        self.assertEqual(final_cart['items'][0]['name'],'Lemon Rice (Regular)')

    def test_track_latest_order_does_not_change_cart(self):
        t=self.token(); h=self.headers(t); self.tool(t,'add_to_cart',{'dish_id':'D2114'}); p=self.tool(t,'preview_order',{}).json(); self.tool(t,'place_order',{'confirmation_id':p['confirmation_id']})
        result=self.client.post('/api/genie/chat',headers=h,json={'messages':[{'role':'user','content':'mera latest order track karo'}]}).json()
        self.assertIn('currently',result['reply'])
        self.assertEqual([x['tool'] for x in result['tool_trace']],['track_order'])

    def place_one(self,token,dish_id='D2114'):
        self.assertEqual(self.tool(token,'add_to_cart',{'dish_id':dish_id}).status_code,200)
        preview=self.tool(token,'preview_order',{}).json()
        return self.tool(token,'place_order',{'confirmation_id':preview['confirmation_id']}).json()

    def test_order_history_remembers_usual_and_genie_previews_it(self):
        token=self.token(); first=self.place_one(token); self.place_one(token)
        history=self.tool(token,'order_history',{}).json()
        self.assertGreaterEqual(len(history),2)
        self.assertEqual(history[0]['dish'],'Mysore Masala Dosa (Regular)')
        restaurant=history[0]['restaurant']
        result=self.client.post('/api/genie/chat',headers=self.headers(token),json={'messages':[{'role':'user','content':f"what's my usual from {restaurant}?"}]}).json()
        self.assertIn('Your usual is Mysore Masala Dosa',result['reply'])
        self.assertEqual([x['tool'] for x in result['tool_trace']],['order_history','add_to_cart','preview_order'])
        self.assertEqual(self.tool(token,'view_cart',{}).json()['total'],272)

    def test_order_status_sse_pushes_each_simulated_transition(self):
        token=self.token(); order=self.place_one(token)
        old_stage=os.environ.get('TWIGGY_ORDER_STAGE_SECONDS'); old_poll=os.environ.get('TWIGGY_ORDER_POLL_SECONDS')
        os.environ['TWIGGY_ORDER_STAGE_SECONDS']='0.12'; os.environ['TWIGGY_ORDER_POLL_SECONDS']='0.02'
        try:
            response=self.client.get(f"/api/orders/{order['order_id']}/stream",headers=self.headers(token))
        finally:
            if old_stage is None: os.environ.pop('TWIGGY_ORDER_STAGE_SECONDS',None)
            else: os.environ['TWIGGY_ORDER_STAGE_SECONDS']=old_stage
            if old_poll is None: os.environ.pop('TWIGGY_ORDER_POLL_SECONDS',None)
            else: os.environ['TWIGGY_ORDER_POLL_SECONDS']=old_poll
        self.assertEqual(response.status_code,200)
        self.assertIn('text/event-stream',response.headers['content-type'])
        for stage in ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED'):
            self.assertIn(stage,response.text)
        foreign=self.token()
        self.assertEqual(self.client.get(f"/api/orders/{order['order_id']}/stream",headers=self.headers(foreign)).status_code,404)

    def test_vague_second_order_asks_before_mutating(self):
        t=self.token(); h=self.headers(t); before=self.tool(t,'view_cart',{}).json()['total']
        result=self.client.post('/api/genie/chat',headers=h,json={'messages':[{'role':'user','content':'mujhe aur order dena h'}]}).json()
        self.assertIn('what dish or cuisine',result['reply'].lower())
        self.assertEqual(self.tool(t,'view_cart',{}).json()['total'],before)

    def test_take_my_second_order_asks_instead_of_repeating_old_dish(self):
        t=self.token(); h=self.headers(t)
        self.tool(t,'add_to_cart',{'dish_id':'D2114'}); preview=self.tool(t,'preview_order',{}).json(); self.tool(t,'place_order',{'confirmation_id':preview['confirmation_id']})
        history=[{'role':'user','content':'egg fried rice under 400'},{'role':'assistant','content':'Order placed.'},{'role':'user','content':'take my second order'}]
        result=self.client.post('/api/genie/chat',headers=h,json={'messages':history}).json()
        self.assertIn('what dish or cuisine',result['reply'].lower())
        self.assertEqual(result['tool_trace'],[])
        self.assertEqual(self.tool(t,'view_cart',{}).json()['items'],[])

    def test_negative_confirmation_cancels_preview_but_keeps_cart(self):
        t=self.token(); h=self.headers(t); self.tool(t,'add_to_cart',{'dish_id':'D2114'}); self.tool(t,'preview_order',{})
        result=self.client.post('/api/genie/chat',headers=h,json={'messages':[{'role':'user','content':'no thanks'}]}).json()
        self.assertIn('cancelled',result['reply'].lower())
        self.assertEqual(self.tool(t,'view_cart',{}).json()['total'],272)
        self.assertEqual(self.tool(t,'place_order',{'confirmation_id':result.get('confirmation_id','invalid')}).status_code,409)


if __name__=='__main__': unittest.main()
