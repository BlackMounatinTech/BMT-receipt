from test_trades_calls import Calls as Base
class Cycles(Base):
 def test_loop(self):
  with self.client.session_transaction() as s:s.update(trades_exp=9999999999,csrf='x')
  def send(op,**kw):return self.client.post('/trades/cycles',json=dict(op=op,**kw),headers={'X-CSRF-Token':'x'})
  report=dict.fromkeys(('what','why','improve','next','audit'),'ok')
  assert self.client.post('/trades/cycles',json={'op':'go'}).status_code==403
  a=send('go').json
  assert send('go').json==a
  from trades import store
  with store.db() as c:c.execute("insert into messages values('m','a','out','hello','today','Sent','','','')")
  assert send('finish',report=report,token=a['token'],verified=True,events=[]).status_code==409
  for phase in ['Outreach','Check','Follow-up']:
   r=send('status').json
   assert r['stage']==phase
   a=send('finish',token=r['token'],events=r['events'],verified=True,report=report).json
   assert send('finish',token=r['token']).status_code==409
  assert a['cycle']==2 and len(a['reports'])==3
  assert len(send('status',lead='a').json['reports'])==1
  assert not send('stop').json['running']
  assert not send('stop').json['running']
