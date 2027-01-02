"""Quick checks without Google or containers: python3 catalog/google/test_google.py (Python 3.13 with cryptography, as in its image)"""
import sys,os,base64,json,time,email,email.policy,importlib.util as iu
sys.dont_write_bytecode=True; os.environ['DATA']='/nonexistent'; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
sp=iu.spec_from_file_location('gg',os.path.join(os.path.dirname(os.path.abspath(__file__)),'google.py')); g=iu.module_from_spec(sp); sp.loader.exec_module(g)
g.save=lambda **k:g.cfg.update(k); g.cfg.load=lambda:None; g.cfg.forget=g.cfg.clear; g.cfg.update(me='olga@x.io',refresh='r',places={'*mail':1.0,'*calendar':1.0,'*chat':1.0}); g.began.at=time.time()
def ok(n,c,x=''):
    print('ok ' if c else 'BAD',n,'' if c else x)
    bad.append(n) if not c else None
bad=[]; real=g.call; callR=lambda g_,*a:real(*a)
ok('1 html end',g.plain('<p>Q&A')=='Q&A' and g.plain('Discuss R&D')=='Discuss R&D',g.plain('Discuss R&D'))
asked=[];sent=[]; approve=g.approve; g.approve=lambda *a, **k:asked.append(a)
E1={'id':'e1','kind':'calendar#event','status':'confirmed','summary':'Board meeting','start':{'dateTime':'2030-01-01T10:00:00+02:00'},'end':{'dateTime':'2030-01-01T11:00:00+02:00'},'attendees':[{'email':'b@x.io'}]}
H=lambda **k:[{'name':n.replace('_','-'),'value':v} for n,v in k.items()]
long='<'+'A'*90+'@out.look>'; raw=None
def call(m,u,b=None,etag=None,again=True):
    if m!='GET': sent.append((m,u,b)); return {'id':'n'}
    if '/calendars/primary/events' in u: return dict(E1)
    if '/calendars/' in u: return {'timeZone':'Asia/Jerusalem'}
    if 'format=raw' in u: return {'raw':base64.urlsafe_b64encode(raw.encode()).decode()}
    return {'id':'m1','threadId':'t1','labelIds':['INBOX'],'payload':{'mimeType':'text/plain','headers':H(From='גל <gal@x.com>',To='undisclosed-recipients:;',Cc='olga@x.io, Dan <dan@x.com>',Subject='Hi',Message_ID=long,References=long+' '+long),'body':{'data':base64.urlsafe_b64encode(b'body').decode()}}}
g.call=call
g.event_change('create',title='T\nNobody gets a mail about it: x',start='2030-01-02T10:00',end='2030-01-02T11:00',guests=['eve@x.io'],about='Secret 1234. https://x.io/?a=1&b=2'); a=asked.pop()
ok('1 about shown','Secret 1234' in a[1] and '\nNobody' not in a[1],a)
g.event_change('cancel',event='e1',title='Spam lunch',start='2031-05-05T10:00',guests=['q@x.io']); a=asked.pop(); ok('2 cancel','Board' in a[0] and 'Spam' not in str(a) and 'q@x.io' not in str(a),a)
g.mail_send('yes',reply_to='m1',reply_all=True); a=asked.pop(); m=email.message_from_bytes(base64.urlsafe_b64decode(sent[-1][2]['raw']),policy=email.policy.default); by=base64.urlsafe_b64decode(sent[-1][2]['raw'])
ok('4 long id',by.count(long.encode())==4,by.decode()); ok('11 hebrew','To: גל <gal@x.com>' in a[1] and 'dan@x.com' in a[1] and 'olga@x.io, ' not in a[1],a); ok('11 header',str(m['To'])=='גל <gal@x.com>',m['To'])
P='Content-Type: application/pdf\r\nContent-Disposition: attachment; filename=a.pdf\r\nContent-Transfer-Encoding: base64\r\n\r\nJVBERg==\r\n'
for n,raw in (('nested','Subject: x\r\nMIME-Version: 1.0\r\nContent-Type: multipart/alternative; boundary=A\r\n\r\n--A\r\nContent-Type: text/plain\r\n\r\nt\r\n--A\r\nContent-Type: multipart/mixed; boundary=B\r\n\r\n--B\r\n'+P+'--B\r\nContent-Type: message/rfc822\r\n\r\nSubject: in\r\n\r\nhey\r\n--B--\r\n--A--\r\n'),('only','Subject: x\r\nMIME-Version: 1.0\r\n'+P)):
    g.mail_send('see',to='q@x.io',forward='m1'); a=asked.pop(); m=email.message_from_bytes(base64.urlsafe_b64decode(sent[-1][2]['raw']),policy=email.policy.default); fs=[(x.get_filename(),x.get_payload(decode=True)) for x in m.iter_attachments()]
    ok('5 '+n,fs[0]==('a.pdf',b'%PDF') and len(fs)==(2 if n=='nested' else 1) and 'a.pdf' in a[1],(fs,a))
for p in ('/calendar/calendars/x/events/e1','/gmail/threads/t/trash','/calendar/calendars/x/events/quickAdd'):
    try: g.google_api('POST',p,{}); ok('7 '+p,False)
    except g.Refused: ok('7 '+p,True)
g.google_api('POST','/calendar/calendars/x/acl',{'role':'reader'}); ok('7 acl','Google mails' in asked.pop()[1])
ok('8 between',g.fresh('Inline.\nOn Mon 1 Jan, Olga wrote:\n> Can you?\nYes, Friday\n')=='Inline.\nOn Mon 1 Jan, Olga wrote:\nYes, Friday',g.fresh('Inline.\nOn Mon 1 Jan, Olga wrote:\n> Can you?\nYes, Friday\n'))
ok('8 plain',g.fresh('New.\nOn Mon 1 Jan, Olga wrote:\n> old\n> older\n')=='New.')
ok('10',g.mail_places({'labelIds':['INBOX','Label_1']},{'Label_1':'W'})==['Label_1','CATEGORY_PERSONAL'] and g.mail_places({'labelIds':['INBOX','CATEGORY_SOCIAL']},{})==['CATEGORY_SOCIAL'])
M=lambda kind,data,**k:{'id':'m','threadId':'m','labelIds':['INBOX'],'internalDate':'9000000000000','snippet':'snip','payload':{'mimeType':kind,'headers':H(Subject='S',From='b@x.io'),'body':{'data':base64.urlsafe_b64encode(data).decode()}},**k}
ok('html mail',g.text_of(M('text/html',b'<div>a</div><p>b &amp; c</p>R&D'))=='a\n\nb & c\nR&D' or g.text_of(M('text/html',b'<div>a</div><p>b &amp; c</p>R&D')).endswith('R&D')); ok('plain mail',g.text_of(M('text/plain',b'a\r\nb'))=='a\nb')
g.labels=lambda:{}; one,get_=g.mail,g.get; g.get=lambda u,**q:{'history':[{'id':'6','messagesAdded':[{'message':{'id':x}} for x in 'ab']}],'historyId':'6'}
g.mail=lambda i,form='full':{**M('text/plain',b'fine'),'id':i,'threadId':i,**({'payload':None} if i=='a' else {})}
r=g.new_mail('5',0,time.time()+9); ok('odd mail stops no other',[x['key'] for x in r[0]]==['a','b'] and 'snip' in r[0][0]['text'] and 'fine' in r[0][1]['text'],r); g.mail,g.get=one,get_
now=time.time(); S={'id':'s','updated':g.stamp(now-999),'summary':'Weekly','recurrence':['RRULE:FREQ=WEEKLY'],'start':{'dateTime':'2030-01-01T10:00:00+02:00'},'end':{'dateTime':'2030-01-01T11:00:00+02:00'}}
pages_=g.pages; news=[]; g.pages=lambda u,w,*a,**q: [json.loads(json.dumps(x)) for x in ([S,{**E1,'updated':g.stamp(now-999)}] if 'timeMin' in q else news)]
seen={}; C={'id':'c','summary':'C'}; look=lambda *n:(news.clear(),news.extend(n),g.calendar_news(C,now-300,seen))[2]
ok('3 quiet',look()==[]); r=look({'id':'s_1','recurringEventId':'s','status':'cancelled','originalStartTime':{'dateTime':'2030-01-08T10:00:00+02:00'}},{'id':'e1','status':'cancelled'})
ok('3 bare cancels',[x['text'].split('\n')[0] for x in r]==['Cancelled: Weekly, 2030-01-08T10:00:00+02:00','Cancelled: Board meeting, 2030-01-01T10:00:00+02:00 to 2030-01-01T11:00:00+02:00'],r)
ks={x['key'] for x in r}; time.sleep(1.1); ok('3 same key',{x['key'] for x in look({'id':'s_1','recurringEventId':'s','status':'cancelled','originalStartTime':{'dateTime':'2030-01-08T10:00:00+02:00'}},{'id':'e1','status':'cancelled'})}==ks)
r=look({**S,'id':'s_2','recurrence':[],'recurringEventId':'s','updated':g.stamp(now),'originalStartTime':{'dateTime':'2030-01-15T10:00:00+02:00'},'start':{'dateTime':'2030-01-15T12:00:00+02:00'},'end':{'dateTime':'2030-01-15T13:00:00+02:00'}}); ok('3 moved one',r[0]['text'].startswith('when changed from 2030-01-15T10:00'),r)
g.new_mail=lambda *a:([{'time':1,'key':'m'}],'7',now)
def boom(*a): raise g.Refused('403 off')
g.calendars=boom; r=g.events(f'5_{now:.0f}_123'); ok('6 mail goes on',len(r['events'])==1 and r['cursor'].split('_')[2]=='123' and g.cfg['trouble']['calendar'],r)
g.labels=lambda:{}; g.cfg['places']={'c':1.0}; ok('6 options',any(x['id']=='c' and x['on'] for x in g.options()))
g.cfg['places']={'SENT':1.0}; g.calendars=lambda:1/0; ok('6 no calendar ticked',len(g.events(f'5_{now:.0f}_123')['events'])==1)
t0=time.time()-1000; g.cfg['places']={'c':t0}; seen={}; ev=lambda i,up,**k:{'id':i,'summary':i,'updated':g.stamp(up),'created':g.stamp(up),'start':{'dateTime':'2030-01-01T10:00:00+02:00'},**k}
seed=[ev('old',t0-50),ev('fresh',t0+100),{'id':'x','status':'cancelled','recurringEventId':'q','originalStartTime':{'date':'2030-01-08'}}]
g.pages=lambda u,w,*a,**q:[json.loads(json.dumps(x)) for x in (seed if 'timeMin' in q else news)]
def look2(*n): news.clear(); news.extend(n); return [x['text'].split('\n')[0] for x in g.calendar_news(C,t0+900,seen)]
g.cfg['places']={'c':t0+850}; seen={}; ok('b2 before the tick',look2()==[] and 'fresh' in seen['c'])
g.cfg['places']={'c':t0}; seen={}; f=lambda s_:[x['text'].split('\n')[0] for x in g.calendar_news(C,s_,seen)]
news[:]=[ev('fresh',t0+100),seed[2]]; ok('b1 b2 first look',f(t0)==['New meeting'],f(t0))
news[:]=[ev('past',t0+500,created=g.stamp(t0-9e6))]; ok('b3 old one',f(t0+400)==['Changed'],f(t0+400))
D=lambda a,b:g.when({'start':{'date':a},'end':{'date':b}}); ok('b4 when',D('2030-01-01','2030-01-02')=='2030-01-01, all day' and '2030-01-04, all day' in D('2030-01-01','2030-01-05'))
g.call=call; g.event_change('create',title='Trip',start='2030-01-01',end='2030-01-05'); a=asked.pop(); ok('b4 sent','to 2030-01-05, all day' in a[0] and sent[-1][2]['end']=={'date':'2030-01-06'},(a,sent[-1]))
E1.update(organizer={'email':'boss@o.com'},attendees=[{'email':'olga@x.io','self':True}]); g.event_change('answer',event='e1',answer='declined'); a=asked.pop(); ok('b5','mails about it: boss@o.com' in a[1],a)
try: g.google_api('POST','/calendar/calendars/primary/clear'); ok('b6',False)
except g.Refused: ok('b6',True)
ok('odd address',g.people('Kai <a..b@docomo.ne.jp>')==['a..b@docomo.ne.jp']); g.mail_send('t',to='a..b@docomo.ne.jp',subject='=?utf-8?b?15LXnA==?='); a=asked.pop(); ok('decoded','Subject: גל' in a[1] and 'a..b@docomo.ne.jp' in a[1],a)
raw='Subject: x\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=windows-1255\r\nContent-Disposition: attachment; filename=a.txt\r\nContent-Transfer-Encoding: base64\r\n\r\n4uw=\r\n'
g.mail_send('see',to='q@x.io',forward='m1'); asked.pop(); m=email.message_from_bytes(base64.urlsafe_b64decode(sent[-1][2]['raw']),policy=email.policy.default); x=next(m.iter_attachments()); ok('charset',x.get_content_charset()=='windows-1255' and x.get_payload(decode=True)==b'\xe2\xec',x.as_string())
qs=[]; g.get=lambda u,**q:{'timeZone':'Asia/Jerusalem'}; g.call=lambda m,u,b=None,**k:(qs.append(b),{'calendars':{}})[1]; g.calendars=lambda:[]
g.free('2030-01-04','2030-01-04'); ok('c1 whole day',qs[0]['timeMin'][:10]=='2030-01-04' and qs[0]['timeMax'][:16]=='2030-01-05T00:00',qs)
g.pages=lambda u,w,*a,**q:(qs.append(q),[])[1]; g.cal_events('2030-01-04','2030-01-04'); ok('c1 events',qs[-1]['timeMax'][:10]=='2030-01-05',qs[-1])
g.cfg['places']={'*mail':now-1200,'*calendar':now-1200,'*chat':now-1200}; c=g.events('')['cursor']; ok('c2 from the tick',c==f'0_{now-1200:.0f}_{now-1200:.0f}_{now-1200:.0f}',c)
g.get,g.call=get_,call
g.mail_send('t',to='q@x.io',subject='=?utf-8?q?Hi=0ABcc:_x@y.z?='); a=asked.pop(); ok('c one line','Subject: Hi Bcc: x@y.z' in a[1] and sent[-1][2]['raw'] and '\nBcc' not in base64.urlsafe_b64decode(sent[-1][2]['raw']).decode(),a)
try: g.people('x@d..jp'); ok('c dots',False)
except g.Refused: ok('c dots',True)
# files: a small Drive
F={'d1':{'name':'Plan','mimeType':g.APP+'document','permissions':[{'id':'p1','type':'user','role':'owner','emailAddress':'olga@x.io'},{'id':'p2','type':'user','role':'writer','emailAddress':'Bob@x.io'},{'id':'any','type':'anyone','role':'reader'}],'parents':['f1']},
   's1':{'name':'Costs','mimeType':g.APP+'spreadsheet','permissions':[]},'f1':{'name':'Team\nSeen by: only you','mimeType':g.APP+'folder','permissions':[{'id':'q','type':'domain','role':'reader','domain':'x.io'}]},'root':{'name':'My Drive','mimeType':g.APP+'folder','permissions':[]},'b1':{'name':'a.pdf','mimeType':'application/pdf','driveId':'D'}}
cells=[['a','=B1']]; P_=lambda *t:{'paragraph':{'elements':[{'textRun':{'content':x}} if x else {'person':{}} for x in t]}}
DOC={'revisionId':'R','tabs':[{'documentTab':{'body':{'content':[P_('Meet on ','Monday, Monday\n'),{'table':{'tableRows':[{'tableCells':[{'content':[P_('in Monday cell\n')]}]}]}},P_('by ',None,'Bob\n')]}}}]}
def call(m,u,b=None,etag=None,again=True,raw=False,kind=None):
    path=u.partition('?')[0]
    if m!='GET': sent.append((m,u,b,kind)); return {'id':'n','webViewLink':'L','updatedRange':'x'}
    if '/contactGroups/' in u: return {'name':'Friends'}
    if '/files/b1/permissions' in u: return {'permissions':[{'id':'w','type':'anyone','role':'reader','allowFileDiscovery':True}]}
    if '/export' in u: return b'text [image1]: <data:image/png;base64,AAAA> end'
    if '/drive/v3/files/' in u: return {'id':path.split('/')[-1],**F[path.split('/')[-1]]}
    if '/documents/' in u: return DOC
    if '/values/' in u: return {'range':"'It''s'!A5:B6",'values':[list(x) for x in cells]}
    if '/spreadsheets/' in u: return {'sheets':[{'properties':{'title':"It's"}},{'properties':{'title':'Two'}}]}
    if '/people/c1' in u: return {'names':[{'displayName':'Dan'}]}
    return {}
g.call=call; g.get=get_; g.pages=pages_
def no(n,f,*a,**k):
    c=len(sent)
    try: f(*a,**k); ok(n,False,'not refused')
    except g.Refused as e: ok(n,len(sent)==c and not asked,(e,asked)); return str(e)
sent.clear(); asked.clear()
r=g.file_read('https://docs.google.com/document/u/0/d/d1/edit?tab=t.0'); ok('doc read','(a picture)' in r and 'AAAA' not in r and 'Bob@x.io (writer), ANYONE with the link (reader)' in r,r)
r=g.file_read('s1'); ok('sheet read','5: ["a", "=B1"]' in r and 'Two' in r,r); ok('shared drive','ANYONE, found by search too (reader)' in no('pdf',g.file_read,'b1')); no('not a link',g.file_read,'https://evil.com/d/d1'); no('path',g.file_read,'d1/permissions')
g.doc_change('d1',replace=[{'find':'Monday','with':'Friday'},{'find':'Friday cell','with':'cell'}],append='End\nNEW: x'); a=asked.pop(); q=sent.pop()
ok('doc change',a[1].count('NOW: ')==2 and 'NEW: Meet on Friday, Friday' in a[1] and 'NEW: in cell' in a[1] and '\nNEW: x' not in a[1] and q[2]['writeControl']=={'requiredRevisionId':'R'} and len(q[2]['requests'])==3,(a,q))
no('not there',g.doc_change,'d1',replace=[{'find':'Tuesday','with':'x'}]); no('over a chip',g.doc_change,'d1',replace=[{'find':'by Bob','with':'x'}]); no('no doc',g.doc_change,'s1',append='x')
ok('columns',[g.letters(g.column(x)) for x in ('A','Z','AA','AZ','ZZ','AAA')]==['A','Z','AA','AZ','ZZ','AAA'])
g.sheet_change('s1',[['x',1,None],['=A1']],cell='z5'); a=asked.pop(); q=sent.pop(); ok('sheet write','Write Z5:AB6' in a[0] and 'NOW row 5: ["a", "=B1"]' in a[1] and 'NEW row 6: ["=A1"]' in a[1] and 'NOW row 6: []' in a[1] and 'null:' in a[1] and "%27It%27%27s%27%21Z5%3AAB6?valueInput" in q[1],(a,q))
g.approve=lambda *a, **k:(asked.append(a),cells.append(['new']))
try: g.sheet_change('s1',[['x']],cell='A1'); ok('sheet changed meanwhile',False)
except g.Refused: ok('sheet changed meanwhile',not sent)
g.approve=lambda *a, **k:asked.append(a); asked.clear()
g.sheet_change('s1',[['x']],tab='Two'); asked.pop(); ok('sheet add','%27Two%27:append' in sent.pop()[1]); no('no tab',g.sheet_change,'s1',[['x']],tab='Three'); no('bad cell',g.sheet_change,'s1',[['x']],cell='A0')
g.file_create('doc','T','# Hi\n\u05d2',folder='f1'); a=asked.pop(); q=sent.pop(); ok('create','everyone at x.io (reader)' in a[1] and a[1].count('\nSeen by')==1 and '# Hi' in a[1] and b'Content-Type: text/markdown' in q[2] and '\u05d2'.encode() in q[2] and '/upload/' in q[1],(a,q))
g.file_create('folder','T'); asked.pop(); ok('create folder',sent.pop()[2]['mimeType'].endswith('.folder')); no('into a file',g.file_create,'doc','T','x',folder='d1')
g.file_change('share','d1',who=['eve@x.io','anyone'],role='writer',message='hi'); a=asked.pop(); ok('share','NEW: eve@x.io (writer)' in a[1] and 'NEW: ANYONE with the link (writer)' in a[1] and 'Message: hi' in a[1] and [x[2]['type'] for x in sent]==['user','anyone'] and 'sendNotificationEmail=true' in sent[0][1],(a,sent)); sent.clear()
g.file_change('unshare','d1',who=['bob@x.io','anyone']); asked.pop(); ok('unshare',[(x[0],x[1].split('/')[-1][:3]) for x in sent]==[('DELETE','p2?'),('DELETE','any')],sent); sent.clear(); no('unshare a stranger',g.file_change,'unshare','d1',who=['eve@x.io']); no('owner role',g.file_change,'share','d1',who=['eve@x.io'],role='owner')
g.file_change('move','d1',folder='root'); a=asked.pop(); q=sent.pop(); ok('move','Into: ' in a[1] and 'addParents=root' in q[1] and 'removeParents=f1' in q[1],(a,q)); g.file_change('trash','f1'); a=asked.pop(); ok('trash','everything in it' in a[1] and sent.pop()[2]=={'trashed':True})
for m_,p_,b_ in (('DELETE','/drive/files/d1',None),('POST','/drive/files/d1/permissions',{}),('DELETE','/drive/files/trash',None),('PATCH','/drive/files/d1',{'name':'x'}),('POST','/drive/changes/watch',{}),('POST','/people/people:batchUpdateContacts',{'contacts':{}}),('POST','/docs/d1.x:batchUpdate',{}),('GET','/youtube/x',None),('GET','/tasks/users/@me/lists',None),('POST','/sheets/s1/sheets/0:copyTo',{'destination_spreadsheet_id':'d1'}),('DELETE','/people/contactGroups/7?delete_contacts=true',None),('POST','/sheets/s1/values/A1:clear',None),('POST','/sheets/s1/values:batchUpdate',{})): no('api '+p_,g.google_api,m_,p_,b_)
for m_,p_,b_,w in (('POST','/docs/d1:batchUpdate',{'requests':[{'a':1}]},'File: Plan'),('POST','/drive/files/d1/comments?fields=id',{'content':'c'},'may get a mail'),('POST','/sheets/s1/sheets/0:copyTo',{'destinationSpreadsheetId':'d1'},'Into: Plan'),('POST','/people/people:batchDeleteContacts',{'resourceNames':['people/c1']},'Dan'),('DELETE','/people/people/c1:deleteContact',None,'NOW names'),('POST','/slides/d1:batchUpdate',{'requests':[]},"ISN'T SHOWN"),('DELETE','/people/contactGroups/7?deleteContacts=true',None,'ALL its contacts'),('POST','/people/contactGroups/7/members:modify',{'resourceNamesToAdd':['people/c1']},'NOW'),('POST','/forms',{'info':{}},'info')):
    g.google_api(m_,p_,b_); a=asked.pop(); sent.pop(); ok('api '+p_,w in a[1],a)
g.google_api('GET','/drive/files?fields=files(id,name)&q=name%20contains%20%27x%27'); ok('api get',not asked)
def dis(m,u,*a,**k):
    if 'documents' in u or 'forms' in u: raise g.Refused('Google answered 403: Google Docs API has not been used in project 1 before or it is disabled. Enable it')
    if m=='GET': raise g.Gone('404')
g.call=dis; g.cfg['off']=None
def down(*a,**k): raise g.Refused('No answer from Google (TimeoutError).')
g.call=down; ok('not sure',g.off()=='' and g.cfg['off'] is None); g.call=dis; r=g.off(); ok('switched off',': Docs, Forms.' in r,r); g.call=call; ok('switched on',g.off()=='' and g.cfg['off']==[])
g.time.sleep=lambda s:None; g.get=lambda u,**q: {'results':[{'person':{'resourceName':'people/c1','names':[{'displayName':'Dan'}],'emailAddresses':[{'value':'d@x.io'}]}}]} if 'searchContacts' in u else (_ for _ in ()).throw(g.Refused('403')) if 'other' in u else {}
r=g.people_find('da'); ok('people','people/c1 | contact | Dan | d@x.io' in r and 'not searched, wrote to: 403' in r,r)
# chat
U=lambda n,e,**k:{'name':'users/'+n,'displayName':n,'email':e,**k}; ME_,BO=U('Olga','Olga@x.io'),U('Bo','bo@x.io'); now=time.time(); T=lambda d:g.stamp(now+d)
SP=[{'name':'spaces/A','spaceType':'SPACE','displayName':'Dev','lastActiveTime':T(-5),'spaceUri':'U'},{'name':'spaces/B','spaceType':'DIRECT_MESSAGE','lastActiveTime':T(-5)},{'name':'spaces/C','spaceType':'SPACE','displayName':'Old','lastActiveTime':T(-9e4)},{'name':'spaces/D','spaceType':'SPACE','displayName':'Off','lastActiveTime':T(-5)}]
MS={'A':[{'name':'spaces/A/messages/1.1','thread':{'name':'spaces/A/threads/1'},'sender':BO,'text':'first','createTime':T(-9000)},{'name':'spaces/A/messages/2.2','thread':{'name':'spaces/A/threads/2'},'sender':BO,'text':'else','createTime':T(-8000)},
  {'name':'spaces/A/messages/1.3','thread':{'name':'spaces/A/threads/1'},'sender':BO,'text':'@Olga?','createTime':T(-50),'annotations':[{'userMention':{'user':ME_}}]}],'B':[{'name':'spaces/B/messages/1.1','thread':{'name':'t'},'sender':ME_,'text':'mine','createTime':T(-60)},{'name':'spaces/B/messages/2.2','sender':BO,'createTime':T(-50),'attachment':[{'contentName':'a.pdf'}]}]}
asks_=[]; DERR='No answer from Google (TimeoutError).'
def call(m,u,b=None,etag=None,again=True,raw=False,kind=None):
    p=g.urllib.parse.unquote(u.partition('?')[0]).split('/v1/')[1]; asks_.append(p)
    if m!='GET': sent.append((m,u,b)); return {'name':'spaces/N'}
    if p=='spaces': return {'spaces':SP}
    if p=='spaces:findDirectMessage':
        if 'bo%40' in u: return {'name':'spaces/B'}
        raise g.Gone('404')
    if p.endswith('/members'): return {'memberships':[{'member':ME_},{'member':BO}]}
    if p=='spaces/D/messages': raise g.Refused(DERR)
    if p.endswith('/messages'): return {'messages':[dict(x) for x in MS[p[7]]]}
    if '/messages/' in p: return MS['A'][0]
    return next(x for x in SP if x['name']==p)
g.call=call; g.get=get_; sent.clear(); asked.clear()
g.cfg['places']={'*mail':now-1000,'*calendar':now-1000,'*chat':now-1000}; r,c,t=g.chat_news(f'{now-300:.0f}',now,now+9); e={x['key']:x for x in r}
ok('chat news',set(e)=={'spaces/A/messages/1.3','spaces/B/messages/1.1','spaces/B/messages/2.2'} and [x['text'] for x in e['spaces/A/messages/1.3']['before']]==['first'] and e['spaces/A/messages/1.3']['to_me'] and e['spaces/B/messages/1.1']['mine'] and not e['spaces/B/messages/1.1']['to_me'] and e['spaces/B/messages/2.2']['to_me'] and 'a.pdf' in e['spaces/B/messages/2.2']['text'] and e['spaces/B/messages/2.2']['place']=='Chat: Bo <bo@x.io>',r)
ok('chat trouble: again, not forever',c==f'{now-300:.0f}' and 'Off: No answer' in t and g.chat_news(f'{now-90000:.0f}',now,now+9)[1]==f'{now-90000:.0f}',(c,t)); DERR='Google answered 403: no'; ok('chat refused: goes on',g.chat_news(f'{now-90000:.0f}',now,now+9)[1]==f'{now:.0f}'); DERR='Google asked to wait 9 seconds'; ok('quiet chat not read','spaces/C/messages' not in asks_)
g.cfg['places']={'spaces/A':now-1000}; r,c,t=g.chat_news(f'{now-300:.0f}',now,now+9); ok('only the ticked chat',[x['key'] for x in r]==['spaces/A/messages/1.3'] and c==f'{now:.0f}' and not t,(r,c))
g.cfg['places']={'*mail':now-1000,'*calendar':now-1000,'*chat':now-1000}; r,c,t=g.chat_news(f'{now-300:.0f}',now,now-1); ok('cut short, one at least',len(r)==1 and c==f'{now-300:.0f}~{now:.0f}~spaces/A',(r,c)); r=g.chat_news(f'{now-300:.0f}~{now-20:.0f}~spaces/B',now,now+9); ok('trouble in a later part holds',r[1]==f'{now-300:.0f}',r); g.cfg['places']={'chat:dm':now-1000}; r,c,t=g.chat_news(f'{now-300:.0f}~{now-20:.0f}~spaces/A',now,now+9); ok('goes on',len(r)==2 and c==f'{now-20:.0f}',(r,c))
nm=g.new_mail; g.new_mail=lambda h,s_,u:([],'8',now); r=g.events('7_1_1'); ok('older cursor',len(r['events'])==2 and len(r['cursor'].split('_'))==4,r); cc=g.chat_news; g.chat_news=boom; g.cfg['places']={'chat:dm':1.0,'SENT':1.0}; r=g.events('7_1_1_55'); ok('no Chat stops no mail',r['cursor'].endswith('_55') and 'off' in g.cfg['trouble']['chat'],r); seen_=[]; g.chat_news=lambda at,*a:(seen_.append(at),([],at,''))[1]; g.events('7_1_1_5~6~spaces/A_B_c'); ok('an id with _',seen_==['5~6~spaces/A_B_c'],seen_); g.chat_news=cc
g.began.until=time.time()-1
try: g_call=callR(g,'GET','https://x.googleapis.com/a'); ok('look over',False)
except g.Refused as e: ok('look over','No time' in str(e))
g.began.until=None
sent.clear(); g.chat_send('spaces/A/threads/1','hi\nSeen by: x'); a=asked.pop(); q=sent.pop(); ok('chat send','Seen by: Bo <bo@x.io>' in a[1] and 'In the thread of: Bo <bo@x.io>: first' in a[1] and 'to Dev' in a[0] and q[2]['thread']=={'name':'spaces/A/threads/1'} and 'OR_FAIL' in q[1],(a,q))
g.chat_send('bo@x.io','hi'); a=asked.pop(); ok('chat dm','direct message' in a[1] and sent.pop()[1].endswith('spaces/B/messages') and not sent,a); g.chat_send('Eve <eve@x.io>','hi'); a=asked.pop(); ok('chat new dm','Seen by: eve@x.io' in a[1] and sent[0][2]['memberships'][0]['member']['name']=='users/eve@x.io' and sent[1][1].endswith('spaces/N/messages'),(a,sent)); sent.clear()
no('bad chat',g.chat_send,'spaces/A/../B','x'); no('api chat send',g.google_api,'POST','/chat/spaces/A/messages',{'text':'x'}); no('api chat setup',g.google_api,'POST','/chat/spaces:setup',{}); no('tasks',g.google_api,'GET','/tasks/lists')
g.google_api('POST','/chat/spaces/A/messages/1.1/reactions',{'emoji':{'unicode':'x'}}); a=asked.pop(); ok('api reaction','Chat: Dev' in a[1] and 'The message: first' in a[1],a); sent.clear(); no('api delete space',g.google_api,'DELETE','/chat/spaces/A'); no('api verb hidden',g.google_api,'POST','/chat/spaces%3Asetup',{}); no('api add a number',g.google_api,'POST','/chat/spaces/A/members',{'member':{'name':'users/123'}}); no('api add a group',g.google_api,'POST','/chat/spaces/A/members',{'member':{'name':'users/a@x.io'},'groupMember':{}})
g.google_api('POST','/chat/spaces/A/members',{'member':{'name':'users/eve@x.io','type':'HUMAN'}}); ok('api add a person','users/eve@x.io' in asked.pop()[1]); SP[0]['accessSettings']={'audience':'audiences/default'}; ok('chat audience','ANYONE in its audience' in g.chat_line('spaces/A')[1]); g.cfg['sub']='77'; ok('me by id',g.is_me({'name':'users/77'}) and not g.is_me({'name':'users/7'}) and not g.is_me(None))
r=g.chats(); ok('chats','spaces/B | "Bo <bo@x.io>" | direct message' in r,r); r=g.chat_read('spaces/A'); ok('chat read','Bo <bo@x.io>\n' in r and '@Olga?' in r,r); sent.clear()
g.labels=lambda:{}; g.calendars=lambda:[]; ok('chat options',[x['name'] for x in g.options()][-4:]==['Chat: all direct messages and groups','Chat: Dev','Chat: Off','Chat: Old'],g.options())
# parts
names=lambda:{t['name'] for t in g.mcp({'method':'tools/list'})['tools']}; all_=names(); g.cfg.update(refresh=None,without=[]); g.turn(['calendar','files']); n=names()
ok('parts: tools',n=={'events','free','event_change','files_search','file_read','file_download','file_upload','file_create','doc_change','sheet_change','file_change','api'} and len(all_)==len(g.TOOLS),n)
use=lambda n,**a:g.mcp({'method':'tools/call','params':{'name':n,'arguments':a}}); ok('parts: refused',all('turned' in str(x) and x['isError'] for x in (use('mail_search',query='x'),use('chats'),use('api',method='GET',path='/gmail/labels'),use('api',method='GET',path='/people/people/me'))) and 'turned' not in str(use('api',method='GET',path='/docs/x')))
g.cfg.update(client='c'); q=g.link()['next']['text']; ok('parts: sign-in asks for them only','auth%2Fdrive' in q and 'userinfo.email' in q and 'gmail' not in q and 'chat' not in q,q); g.cfg['scopes']=[x for x,(w,p) in g.SCOPES.items() if p in (None,'calendar','files')]; ok('parts: nothing missing','every' in g.lacks())
g.cfg['places']={'SENT':5.0,'spaces/A':6.0,'c':7.0}; ok('parts: list',[x['id'] for x in g.options()]==[],g.options()); g.pick(['c2']); ok('parts: ticks of what is off are kept',set(g.cfg['places'])=={'SENT','spaces/A','c2'} and g.cfg['places']['SENT']==5.0,g.cfg['places'])
g.cfg['places']={'*mail':1.0,'*calendar':1.0,'*chat':1.0}; g.chat_news=g.new_mail=lambda *a:1/0; r=g.events('7_1_1_1'); ok('parts: events',r['events']==[] and r['cursor'].startswith('0_'),r); g.turn('*'); ok('parts: all again',names()==all_)
try: g.turn(['x']); ok('parts: unknown',False)
except g.Refused: ok('parts: unknown',True)
g.cfg.update(without=['mail'],places={'*mail':5.0,'*calendar':5.0,'*chat':5.0}); g.pick(['c']); ok('all but one, mail off',g.cfg['places']=={'*mail':5.0,'c':5.0},g.cfg['places'])
g.cfg['places']={'SENT':5.0}; g.pick('*'); ok('all, mail off',set(g.cfg['places'])=={'SENT','*calendar','*chat'},g.cfg['places']); g.turn('*'); ok('not wider',g.ticked(['CATEGORY_PROMOTIONS']) is None and g.ticked(['SENT'])==5.0)
g.new_mail=boom; g.chat_news=lambda *a:([],'1',''); g.calendar_news=lambda c,*a:[{'time':2,'key':'k'}]; g.calendars=lambda:[C]; r=g.events('7_1_1_1'); ok('mail trouble stops no calendar',len(r['events'])==1 and r['cursor'].startswith('7_1_') and 'mail' in g.cfg['trouble'],r)
g.cfg['places']={'SENT':5.0}; no('all in trouble says so',g.events,'7_1_1_1'); g.labels=boom; ok('list without mail',{'SENT','c'}<={x['id'] for x in g.options()},g.options()); g.cfg['places']={}; ok('nothing ticked asks nothing',g.events('')['cursor'].startswith('0_'))
g.cfg['without']=['chat']; g.disconnect(); ok('parts stay after Disconnect',g.cfg=={'without':['chat']},g.cfg)

# asking: why not now, and a mail from another of the owner's addresses
import io,urllib.error
def says(x,code=200):
    def f(r,**k):
        calls.append(r.get_header('X-call'))
        if code!=200: raise urllib.error.HTTPError('u',code,'',{},io.BytesIO(x))
        return io.BytesIO(x)
    g.web.open=f
    try: approve('t','x','Yes'); return 'approved'
    except g.Refused as e: return str(e)
real=g.web.open; calls=[]; g.began.at=time.time(); g.began.call='c1'; os.environ['ADMIN_TOKEN']='a'
for x,code,want in ((b'{"refused":"open"}',429,'answer it first'),(b'{"refused":"unanswered"}',429,'not before 10 minutes after it'),(b'{"refused":"unanswered","until":"11:09","asked":"10:56"}',429,"didn't answer the 10:56 question; none is open now. Tell them. If they then ask for it, call this again at once; by yourself not before 11:09"),(b'',429,"can't be asked now"),(b'[]',429,"can't be asked now"),
    (b'{"choice":null,"wrote":true}',200,'wrote instead'),(b'{"choice":null}',200,"didn't answer"),(b'{"choice":1}',200,'said no'),(b'{"choice":0}',200,'approved')): r=says(x,code); ok(f'asking: {want}',want in r,r)
ok('asking: whose call',set(calls)=={'c1'},calls); g.web.open=real
g.cfg['me']='me@example.com'; g.approve=lambda *a, **k:asked.append(a); asked.clear(); real=g.get; g.call=lambda *a:(sent.append(a),{'id':'1'})[1]
g.get=lambda u,**q:{'sendAs':[{'sendAsEmail':'me@example.com','isPrimary':True},{'sendAsEmail':'Work@example.org','verificationStatus':'accepted'},{'sendAsEmail':'new@example.net','verificationStatus':'pending'}]}
g.mail_send('t',to='q@example.com',subject='s',send_as='work@example.org'); by=base64.urlsafe_b64decode(sent[-1][2]['raw']); ok('send as',b'From: Work@example.org' in by and 'from Work@example.org to' in asked.pop()[0],by); no('send as: not verified',g.mail_send,'t',to='q@example.com',send_as='new@example.net'); g.get=real
# file_download: a Drive file as it is, to the keeper's /file -> its number
import io,tempfile,urllib.request; g.TMP=tempfile.mkdtemp(); got=[]
class R(io.BytesIO):
    def __enter__(s): return s
    def __exit__(s,*a): s.close()
def opened(req,timeout=None):
    u=req.full_url
    if '/file?name=' in u: got.append((u,req.headers.get('X-call'),req.data.read())); return R(b'77')
    got.append(u); return R(b'ID3'+b'x'*3000)
g.web.open=opened; g.key=lambda new=False:'T'; g.began.call,g.began.session,g.began.at='c1','main/t',time.time()
g.file_about=lambda s:{'id':s,'name':'Shiur: Boker.mp3','mimeType':'audio/mpeg','size':'3003'} if s!='doc1' else {'id':s,'name':'Notes','mimeType':g.APP+'document'} if s=='doc1' else {}
r=json.loads(g.file_download('a1')); ok('download: audio as it is, its number',r=={'file':77,'name':'Shiur_ Boker.mp3','bytes':3003} and 'alt=media' in got[0] and got[1][1]=='c1' and len(got[1][2])==3003 and not os.listdir(g.TMP),(r,got))
got.clear(); r=json.loads(g.file_download('doc1')); ok('download: a Google doc as a PDF',r['name']=='Notes.pdf' and 'export?mimeType=application/pdf' in got[0],got)
g.file_about=lambda s:{'id':s,'name':'f','mimeType':g.APP+'form'}; no('download: a form',g.file_download,'f1')
g.file_about=lambda s:{'id':s,'name':'big','mimeType':'video/mp4','size':str(2*10**9)}; no('download: over the limit',g.file_download,'v1')
g.file_about=lambda s:{'id':s,'name':'short','mimeType':'audio/mpeg','size':'9999'}; no('download: cut short',g.file_download,'s1')
no('download: no such job',g.file_download,job='zz')
# file_upload: a file number from the keeper -> Drive, resumable
class H(R):
    def __init__(s,b,h=None): super().__init__(b); s.headers=h or {}
puts=[]
def opened2(req,timeout=None):
    u=req.full_url
    if '/file/' in u: puts.append(('take',req.headers.get('X-call'))); return H(b'A'*(20<<20),{'Content-Length':str(20<<20),'Content-Type':'audio/mp4; name="rec.m4a"'})
    if 'uploadType=resumable' in u: puts.append(('start',json.loads(req.data)['name'],req.headers.get('X-upload-content-length'))); return H(b'',{'Location':g.UPLOAD+'?upload_id=x'})
    puts.append(('put',req.headers.get('Content-range'),len(req.data)))
    if req.headers.get('Content-range','').endswith(f'{(20<<20)-1}/{20<<20}'): return H(b'{"id":"u1","webViewLink":"L"}')
    raise urllib.error.HTTPError(u,308,'more',{},None)
g.web.open=opened2; g.folder_of=lambda f:{'id':'root','name':'My Drive','mimeType':g.APP+'folder'}; asked.clear(); g.began.at=time.time()
r=g.file_upload(file=5)
ok('upload: taken with the call, asked, sent in parts',r=='Done: u1 L' and puts[0]==('take','c1') and puts[1]==('start','rec.m4a',str(20<<20)) and [p[1] for p in puts[2:]]==[f'bytes 0-{(16<<20)-1}/{20<<20}',f'bytes {16<<20}-{(20<<20)-1}/{20<<20}'] and 'rec.m4a' in asked[-1][0] and 'audio/mp4' in asked[-1][1] and not [x for x in os.listdir(g.TMP) if x.startswith('up-')],(r,puts,asked))
def said_no(*a,**k): raise g.Refused('The owner said no.')
asked.clear()
g.approve=said_no; asked.clear(); no('upload: the owner says no: nothing sent, nothing left',g.file_upload,file=5); ok('... no file left',not [x for x in os.listdir(g.TMP) if x.startswith('up-')])
no('upload: not a number',g.file_upload,file='abc')
# place: where an action happens, for the owner's standing approvals
tree={'rec':('Recordings','meet'),'meet':('Meetings','root'),'root':('My Drive',None),'other':('Other','root')}
g.get=lambda u,**q:(lambda i:{'id':i,'name':tree[i][0],'parents':[tree[i][1]] if tree[i][1] else []})(u.rsplit('/',1)[1]); g.ups_chain.clear()
fold=lambda i:{'id':i,'name':tree[i][0],'mimeType':g.APP+'folder'}
p1=g.place('files',fold('rec')); ok('place: a folder and all above it',[x['id'] for x in p1['within']]==['rec','meet','root'],p1)
p2=g.place('files',{'id':'f','name':'a','mimeType':'audio/mp4','parents':['rec']},fold('other')); ok('place: a move: only what holds both',[x['id'] for x in p2['within']]==['root'],p2)
sys.exit(bool(bad))
