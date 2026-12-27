"""Quick checks without Google or containers: python3 catalog/google/test_google.py (Python 3.13, as in its image)"""
import sys,os,base64,json,time,email,email.policy,importlib.util as iu
sys.dont_write_bytecode=True; os.environ['DATA']='/nonexistent'
sp=iu.spec_from_file_location('gg',os.path.join(os.path.dirname(os.path.abspath(__file__)),'google.py')); g=iu.module_from_spec(sp); sp.loader.exec_module(g)
g.save=lambda **k:g.cfg.update(k); g.cfg.update(me='olga@x.io',refresh='r',places={'*':1.0}); g.began.at=time.time()
def ok(n,c,x=''):
    print('ok ' if c else 'BAD',n,'' if c else x)
    bad.append(n) if not c else None
bad=[]
ok('1 html end',g.plain('<p>Q&A')=='Q&A' and g.plain('Discuss R&D')=='Discuss R&D',g.plain('Discuss R&D'))
asked=[];sent=[]; g.approve=lambda *a:asked.append(a)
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
news=[]; g.pages=lambda u,w,*a,**q: [json.loads(json.dumps(x)) for x in ([S,{**E1,'updated':g.stamp(now-999)}] if 'timeMin' in q else news)]
seen={}; C={'id':'c','summary':'C'}; look=lambda *n:(news.clear(),news.extend(n),g.calendar_news(C,now-300,seen))[2]
ok('3 quiet',look()==[]); r=look({'id':'s_1','recurringEventId':'s','status':'cancelled','originalStartTime':{'dateTime':'2030-01-08T10:00:00+02:00'}},{'id':'e1','status':'cancelled'})
ok('3 bare cancels',[x['text'].split('\n')[0] for x in r]==['Cancelled: Weekly, 2030-01-08T10:00:00+02:00','Cancelled: Board meeting, 2030-01-01T10:00:00+02:00 to 2030-01-01T11:00:00+02:00'],r)
ks={x['key'] for x in r}; time.sleep(1.1); ok('3 same key',{x['key'] for x in look({'id':'s_1','recurringEventId':'s','status':'cancelled','originalStartTime':{'dateTime':'2030-01-08T10:00:00+02:00'}},{'id':'e1','status':'cancelled'})}==ks)
r=look({**S,'id':'s_2','recurrence':[],'recurringEventId':'s','updated':g.stamp(now),'originalStartTime':{'dateTime':'2030-01-15T10:00:00+02:00'},'start':{'dateTime':'2030-01-15T12:00:00+02:00'},'end':{'dateTime':'2030-01-15T13:00:00+02:00'}}); ok('3 moved one',r[0]['text'].startswith('when changed from 2030-01-15T10:00'),r)
g.new_mail=lambda *a:([{'time':1,'key':'m'}],'7',now)
def boom(*a): raise g.Refused('403 off')
g.calendars=boom; r=g.events(f'5_{now:.0f}_123'); ok('6 mail goes on',len(r['events'])==1 and r['cursor'].endswith('_123') and g.cfg['trouble'],r)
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
g.cfg['places']={'*':now-1200}; c=g.events('')['cursor']; ok('c2 from the tick',c==f'0_{now-1200:.0f}_{now-1200:.0f}',c)
g.get,g.call=get_,call
g.mail_send('t',to='q@x.io',subject='=?utf-8?q?Hi=0ABcc:_x@y.z?='); a=asked.pop(); ok('c one line','Subject: Hi Bcc: x@y.z' in a[1] and sent[-1][2]['raw'] and '\nBcc' not in base64.urlsafe_b64decode(sent[-1][2]['raw']).decode(),a)
try: g.people('x@d..jp'); ok('c dots',False)
except g.Refused: ok('c dots',True)
sys.exit(bool(bad))
