import json,os,sys,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crm_schedules as schedule
import crm_calling as calling
import crm_store as store
import crm_booking as booking
import crm_web

NOW=datetime(2026,11,25,18,tzinfo=timezone.utc)
def lead(n,zone,weekly):
    return dict(id=n,company=str(n),call_zone=zone,lead_timezone='',business_hours=json.dumps({'weekly':weekly}))

class ScheduleTests(unittest.TestCase):
    def early_lead(self,n,zone,periods):
        row=lead(n,zone,{str(i):periods for i in range(5)})
        hours=json.loads(row['business_hours'])
        hours.update(source='Official company hours',source_url='https://example.com/contact',checked_at='2026-11-25')
        row['business_hours']=json.dumps(hours)
        return row

    def test_early_morning_window_boundaries_and_confirmed_zones(self):
        rows=[self.early_lead(1,'Eastern',[[420,1020]]),self.early_lead(2,'Central',[[360,1020]]),
              self.early_lead(3,'Eastern',[[540,1020]]),self.early_lead(4,'Eastern',[[300,420]]),
              self.early_lead(5,'Eastern',[[539,1020]]),self.early_lead(6,'',[[420,1020]])]
        selected=schedule.select('early-morning',rows,NOW)
        self.assertEqual([r['id'] for r in selected],[1,2,5])
        self.assertEqual([r['opening_minute'] for r in selected],[300,300,419])
        self.assertEqual(list(schedule.NAMES)[:2],['early-morning','morning'])
        self.assertEqual(schedule.kind_for('schedule:early-morning'),'early-morning')
        weekend=datetime(2026,11,28,18,tzinfo=timezone.utc)
        self.assertEqual(schedule.select('early-morning',rows,weekend)[0]['schedule_date'],'2026-11-30')

    def test_early_morning_excludes_unverified_and_nonstaffed_hours(self):
        rows=[self.early_lead(1,'Eastern',[[30,1410]]),self.early_lead(2,'Eastern',[[0,1440]]),
              self.early_lead(3,'Eastern',[[720,1020]]),self.early_lead(4,'Eastern',[[720,660]]),
              self.early_lead(5,'Eastern',[[0,1020]]),self.early_lead(6,'Eastern',[[420,1020]]),
              self.early_lead(7,'Eastern',[[420,1020]]),self.early_lead(8,'Eastern',[[420,1020]])]
        for row,key in [(rows[5],'source_url'),(rows[6],'checked_at')]:
            hours=json.loads(row['business_hours']);hours.pop(key);row['business_hours']=json.dumps(hours)
        rows[7]['last_called_at']='2026-11-24T16:00:00+00:00'
        self.assertEqual(schedule.select('early-morning',rows,NOW),[])

    def test_early_morning_ignores_weekend_hours_outside_target_window(self):
        row=self.early_lead(1,'Eastern',[[420,1020]])
        hours=json.loads(row['business_hours'])
        hours['weekly'].update({'5':[[0,1440]],'6':[[720,1020]]})
        row['business_hours']=json.dumps(hours)
        monday=datetime(2026,11,30,18,tzinfo=timezone.utc)
        selected=schedule.select('early-morning',[row],monday)
        self.assertEqual([r['id'] for r in selected],[1])
        self.assertEqual(selected[0]['opening_minute'],300)
        from datetime import date
        self.assertEqual(schedule.early_morning_periods(row,date(2026,11,28)),[])
        hours['weekly']['0']=[[0,1440]];row['business_hours']=json.dumps(hours)
        self.assertEqual(schedule.select('early-morning',[row],monday),[])

    def test_early_priority_import_batch_is_first_and_called_leads_disappear(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'BMT_DATA_DIR':tmp}):
            def seed(company,phone):return dict(company=company,phone=phone,location='New York, NY',email='',contact='',need='',website='',call_zone='Eastern')
            calling.import_list('Existing',[seed('A existing','2125550100')],True)
            result=calling.import_list('Early priority',[seed('Z priority','2125550101')],True,'early-morning')
            rows=schedule.imported()
            with store.connect() as con:
                for row in rows:
                    opening=420 if row['company']=='Z priority' else 390
                    hours=json.loads(self.early_lead(row['id'],'Eastern',[[opening,1020]])['business_hours'])
                    con.execute('UPDATE crm_leads SET business_hours=? WHERE id=?',(json.dumps(hours),row['id']))
            rows=schedule.imported();selected=schedule.select('early-morning',rows,NOW)
            self.assertEqual([r['company'] for r in selected],['Z priority','A existing'])
            priority=selected[0];self.assertEqual(priority['early_priority'],1)
            self.assertEqual([r['company'] for r in schedule.select('morning',rows,NOW)],['A existing','Z priority'])
            calling.outcome('schedule:early-morning',priority['id'],priority['revision'],'No answer')
            self.assertEqual([r['company'] for r in schedule.select('early-morning',schedule.imported(),NOW)],['A existing'])
            self.assertEqual(calling.call_counts()['total'],1)
            self.assertEqual(calling.items(result['list_id'])[0]['last_call_outcome'],'No answer')
            self.assertEqual(calling.lists()[0]['name'],'BMT USA Marketing Leads Early Morning List 1')

    def test_morning_needs_open_at_six_and_order_is_our_opening_time(self):
        rows=[lead(1,'Eastern',{'2':[[480,1020]]}),lead(2,'Central',{'2':[[360,1020]]}),
              lead(3,'Eastern',{'2':[[540,1020]]}),lead(4,'Pacific (US)',{'2':[[360,1020]]})]
        result=schedule.select('morning',rows,NOW)
        self.assertEqual([r['id'] for r in result],[2,1])
        self.assertEqual([r['opening_minute'] for r in result],[300,360])

    def test_daytime_evening_and_unknown_hours(self):
        rows=[lead(1,'Pacific (US)',{'2':[[420,1020]]}),lead(2,'Mountain',{'2':[[480,1140]]}),
              lead(3,'Eastern',{'2':[[480,1020]]}),lead(4,'Pacific (US)',{}),
              lead(5,'Pacific (US)',{'2':[]})]
        self.assertEqual([r['id'] for r in schedule.select('daytime',rows,NOW)],[1,2])
        self.assertEqual({r['id'] for r in schedule.select('evening',rows,NOW)},{1,2})
        self.assertEqual(schedule.select('daytime',rows,NOW)[0]['opening_minute'],480)

    def test_weekends_and_overnight_periods(self):
        rows=[lead(1,'Pacific (US)',{'5':[[360,720]],'6':[]}),
              lead(2,'Eastern',{'5':[[480,720]],'6':[[600,840]]}),
              lead(3,'Arizona',{'4':[[1320,120]]})]
        sat=schedule.select('saturday',rows,NOW)
        self.assertEqual([r['id'] for r in sat],[3,2,1])
        self.assertEqual([r['opening_minute'] for r in sat],[0,360,420])
        self.assertEqual([r['id'] for r in schedule.select('sunday',rows,NOW)],[2])

    def test_saturday_prioritizes_sourced_normal_hours_before_noon_midnight_and_overnight(self):
        rows=[lead(1,'Arizona',{'5':[[0,1440]]}),
              lead(2,'Arizona',{'5':[[420,1020]]}),
              lead(3,'Arizona',{'5':[[360,1080]]}),
              lead(4,'Arizona',{'5':[[720,1080]]}),
              lead(5,'Arizona',{'5':[[360,720]]}),
              lead(6,'Arizona',{'5':[[480,300]]}),
              lead(7,'Arizona',{'5':[[300,1020]]})]
        for row in rows[:-1]:
            hours=json.loads(row['business_hours'])
            hours.update(source='Company website',source_url='https://example.com/hours',checked_at='2026-11-28')
            row['business_hours']=json.dumps(hours)
        result=schedule.select('saturday',rows,NOW)
        self.assertEqual([r['id'] for r in result],[3,2,7,1,5,6,4])
        self.assertEqual([r['position'] for r in result],list(range(7)))
        self.assertEqual(len(result),len(rows))

    def test_saturday_checks_company_local_hours_not_converted_noon(self):
        # Eastern 2 PM closes at noon at home: still an ordinary published closing.
        normal=lead(1,'Eastern',{'5':[[480,840]]})
        # Eastern noon closes at 10 AM at home: still gets the requested lower priority.
        noon=lead(2,'Eastern',{'5':[[360,720]]})
        self.assertEqual([r['id'] for r in schedule.select('saturday',[noon,normal],NOW)],[1,2])
        # The requested sorting change applies only to Saturday.
        normal['business_hours']=json.dumps({'weekly':{'6':[[480,840]]}})
        noon['business_hours']=json.dumps({'weekly':{'6':[[360,720]]}})
        self.assertEqual([r['id'] for r in schedule.select('sunday',[normal,noon],NOW)],[2,1])

    def test_priority_batch_precedes_ordinary_hours_but_not_suspect_hours(self):
        rows=[lead(1,'Arizona',{'5':[[360,1020]]}),
              lead(2,'Arizona',{'5':[[480,1020]]}),
              lead(3,'Arizona',{'5':[[420,1020]]}),
              lead(4,'Arizona',{'5':[[0,1440]]})]
        for r in rows:
            h=json.loads(r['business_hours']);h.update(source='Published',source_url='https://example.com',checked_at='2026-11-28')
            r['business_hours']=json.dumps(h)
        for r in rows[1:]:r['saturday_priority']=1
        self.assertEqual([r['id'] for r in schedule.select('saturday',rows,NOW)],[3,2,1,4])

    def test_priority_import_persists_and_rejects_invalid_schedule(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'BMT_DATA_DIR':tmp}):
            seed=dict(company='Builder',phone='2065550100',location='Seattle, WA',email='',contact='',need='',website='',call_zone='Pacific (US)')
            with self.assertRaises(ValueError):calling.import_list('Bad',[seed],True,'unknown')
            result=calling.import_list('Saturday',[seed],True,'saturday')
            rows=schedule.imported()
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]['saturday_priority'],1)
            self.assertEqual(calling.call_counts()['total'],0)

    def test_24_hour_periods_merge_across_company_local_midnight(self):
        row=lead(1,'Pacific (US)',{str(i):[[0,1440]] for i in range(7)})
        result=schedule.select('daytime',[row],NOW)[0]
        self.assertEqual((result['opening_minute'],result['closing_minute']),(0,1440))

    def test_us_daylight_saving_conversion(self):
        row=lead(1,'Eastern',{'2':[[480,1020]]})
        summer=datetime(2026,7,1,18,tzinfo=timezone.utc)
        self.assertEqual(schedule.select('morning',[row],summer),[]) # Now +3, outside +1/+2.
        self.assertEqual(schedule.select('morning',[row],NOW)[0]['opening_minute'],360)

    def test_shared_history_across_lists_and_no_duplicate_call_events(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'BMT_DATA_DIR':tmp}):
            result=calling.import_list('Original',[dict(company='Builder',phone='2065550100',location='Seattle, WA',email='',contact='',need='',website='',call_zone='Pacific (US)')],True)
            row=calling.items(result['list_id'])[0]
            weekly={str(i):[[360,1200]] for i in range(7)}
            with store.connect() as con:con.execute('UPDATE crm_leads SET business_hours=? WHERE id=?',(json.dumps({'weekly':weekly}),row['id']))
            calling.save_notes(row['id'],'Try owner tomorrow',0)
            calling.outcome('schedule:daytime',row['id'],row['revision'],'Follow up','Try owner tomorrow')
            for name in ('daytime','evening','saturday','sunday'):
                self.assertEqual(calling.items('schedule:'+name),[])
            item=calling.called()[0]
            self.assertEqual(item['last_call_outcome'],'Follow up')
            self.assertTrue(item['last_called_at'])
            self.assertEqual(item['call_notes'],'Try owner tomorrow')
            self.assertEqual(calling.call_counts()['total'],1)
            with self.assertRaises(store.Conflict):calling.outcome('schedule:evening',row['id'],row['revision'],'No answer')
            self.assertEqual(calling.call_counts()['total'],1)
            self.assertEqual(len(store.list_leads()),1)
            lists=calling.lists()
            self.assertEqual([l['kind'] for l in lists[:len(schedule.NAMES)]],list(schedule.NAMES))
            self.assertEqual(len(lists),10)
            self.assertEqual(lists[6]['id'],'dm-leads')
            self.assertEqual(lists[7]['id'],'warm-leads')
            self.assertEqual(lists[8]['id'],'schedule:research')
            self.assertEqual(calling.items(result['list_id'])[0]['last_call_outcome'],'Follow up')

    def test_dedicated_outreach_queues_do_not_seed_automatic_schedules(self):
        import crm_outreach_inbox as inbox
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'BMT_DATA_DIR':tmp}):
            store.list_leads()
            ids=[]
            for list_id in ('dm-leads','warm-leads'):
                n=store.add_lead(list_id,phone='2065550100',stage='Prospect')
                ids.append(n)
                with store.connect() as con:
                    calling.schema(con)
                    inbox.schema(con)
                    con.execute('INSERT INTO crm_call_lists(id,name,created_at) VALUES(?,?,?)',(list_id,list_id,store.now()))
                    con.execute('INSERT INTO crm_call_items VALUES(?,?,0,NULL,NULL)',(list_id,n))
                    con.execute('INSERT INTO crm_outreach_call_handoffs(lead_id,pushed_at,summary,channel,account,list_id) VALUES(?,?,?,?,?,?)',(n,store.now(),'Call context','Instagram','Michael',list_id))
                    con.execute('UPDATE crm_leads SET lead_timezone=?,business_hours=? WHERE id=?',('America/Denver',json.dumps({'weekly':{str(i):[[360,1200]] for i in range(7)}}),n))
            self.assertEqual(schedule.imported(),[])
            self.assertEqual([r['id'] for r in calling.items('warm-leads')],[ids[1]])
            self.assertEqual([r['id'] for r in calling.items('dm-leads')],[ids[0]])

    def test_booking_from_a_schedule_uses_imported_list(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'BMT_DATA_DIR':tmp}):
            result=calling.import_list('Original',[dict(company='Builder',phone='2065550100',location='Seattle, WA',email='',contact='',need='',website='',call_zone='Pacific (US)')],True)
            row=calling.items(result['list_id'])[0]
            host={'id':'michael','name':'Michael','email':'host@example.com','calendar_id':'host@example.com','zoom_user':'host@example.com'}
            data=dict(host_id='michael',contact='Pat',email='pat@example.com',date='2030-01-02',time='10:00',zone='Pacific (US)',revision=row['revision'],list_id='schedule:daytime')
            with patch.object(booking,'connection_status',return_value={'ready':True}),patch.object(booking,'hosts',return_value=[host]),patch.object(booking,'resume',side_effect=lambda n:n):
                job=booking.create(row['id'],data)
            with store.connect() as con:
                payload=json.loads(con.execute('SELECT payload FROM crm_booking_jobs WHERE id=?',(job,)).fetchone()[0])
            self.assertEqual(payload['list_id'],result['list_id'])
            self.assertEqual(calling.items(result['list_id'])[0]['last_call_outcome'],'Book meeting')

    def test_called_tab_deduplicates_company_and_keeps_source_sheets_and_notes(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'BMT_DATA_DIR':tmp}):
            seed=dict(company='Builder',phone='2065550100',location='Seattle, WA',email='',contact='',need='',website='',call_zone='Pacific (US)')
            first=calling.import_list('Original',[seed],True)
            second=calling.import_list('Another sheet',[seed],True)
            row=calling.items(first['list_id'])[0]
            with store.connect() as con:
                con.execute('UPDATE crm_leads SET business_hours=? WHERE id=?',(json.dumps({'weekly':{str(i):[[0,1440]] for i in range(7)}}),row['id']))
            calling.save_notes(row['id'],'Owner asked for an email',0)
            calling.outcome('schedule:daytime',row['id'],row['revision'],'No answer','Owner asked for an email')
            for name in schedule.NAMES:
                self.assertFalse(any(r['id']==row['id'] for r in calling.items('schedule:'+name)))
            response=crm_web.app.test_client().get('/api/calling/called')
            self.assertEqual(response.status_code,200)
            called=response.json['leads']
            self.assertEqual(len(called),1)
            self.assertEqual(called[0]['call_notes'],'Owner asked for an email')
            self.assertEqual(called[0]['last_call_outcome'],'No answer')
            for source in (first,second):
                self.assertEqual(len(calling.items(source['list_id'])),1)
                url='/api/calling/lists/'+source['list_id']
                self.assertEqual(crm_web.app.test_client().get(url).json['leads'],[])
                self.assertEqual(crm_web.app.test_client().get(url+'?view=source').json['leads'][0]['id'],row['id'])
            self.assertEqual(calling.call_counts()['total'],1)

    def test_call_saved_elsewhere_completes_an_open_handoff(self):
        import crm_outreach_inbox as inbox
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'BMT_DATA_DIR':tmp}):
            company=dict(company='Builder',phone='2065550100',location='Seattle, WA',email='',contact='',need='',website='',call_zone='Pacific (US)')
            source=calling.import_list('Source sheet',[company],True)['list_id']
            row=calling.items(source)[0]
            with store.connect() as con:
                inbox.schema(con)
                con.execute('INSERT INTO crm_call_lists(id,name,created_at) VALUES(?,?,?)',('warm-leads','Warm leads',store.now()))
                con.execute('INSERT INTO crm_call_items VALUES(?,?,0,NULL,NULL)',('warm-leads',row['id']))
                con.execute('INSERT INTO crm_outreach_call_handoffs(lead_id,pushed_at,summary,channel,account,list_id) VALUES(?,?,?,?,?,?)',
                            (row['id'],store.now(),'Owner requested a call','Facebook','Michael','warm-leads'))
            self.assertEqual([r['id'] for r in calling.items('warm-leads')],[row['id']])
            calling.outcome(source,row['id'],row['revision'],'Called')
            self.assertEqual(calling.items('warm-leads'),[])
            self.assertEqual(calling.items('schedule:research'),[])
            self.assertEqual(calling.call_counts()['total'],1)
            self.assertEqual([r['id'] for r in calling.called()],[row['id']])
            # Older releases recorded only the source membership. Its timestamp
            # still closes a handoff that was already open when the call was saved.
            with store.connect() as con:
                con.execute("UPDATE crm_call_items SET called_at=NULL,outcome=NULL WHERE list_id='warm-leads'")
                con.execute("UPDATE crm_outreach_call_handoffs SET pushed_at='2025-01-01T00:00:00+00:00'")
            self.assertEqual(calling.items('warm-leads'),[])
            self.assertTrue(inbox.snapshot(lead_id=row['id'])['conversations'][0]['dm_call_handoff']['completed'])

    def test_called_tab_recovers_legacy_items_without_a_call_event(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'BMT_DATA_DIR':tmp}):
            result=calling.import_list('Legacy',[dict(company='Legacy builder',phone='2065550100',location='',email='',contact='',need='',website='',call_zone='Pacific (US)')],True)
            with store.connect() as con:
                con.execute("UPDATE crm_call_items SET outcome='Not interested',called_at='2026-11-27T20:00:00+00:00' WHERE list_id=?",(result['list_id'],))
            row=calling.called()[0]
            self.assertEqual(row['last_call_outcome'],'Not interested')
            self.assertEqual(row['last_called_at'],'2026-11-27T20:00:00+00:00')

if __name__=='__main__':unittest.main()
