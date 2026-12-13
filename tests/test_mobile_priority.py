import json,sys,unittest
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crm_schedules as schedules

NOW=datetime(2026,12,13,20,tzinfo=timezone.utc)
def row(i,zone,opening=420,priority=True,weekly=None):
    hours={'weekly':weekly if weekly is not None else {str(d):[[opening,1020]] for d in range(5)},'source':'Published business hours','source_url':'https://example.com/contact','checked_at':'2026-12-13'}
    return dict(id=i,company=f'Company {i}',call_zone=zone,lead_timezone='',business_hours=json.dumps(hours),mobile_priority=priority)

class MobilePriorityTests(unittest.TestCase):
    def test_actual_openings_convert_to_bc_and_entire_batch_precedes_old(self):
        leads=[row(1,'Eastern'),row(2,'Central'),row(3,'Mountain'),row(4,'Pacific (US)'),row(5,'',weekly={}),row(6,'Eastern',360,False)]
        out=schedules.select('mobile-priority',leads,NOW)
        self.assertEqual([x['id'] for x in out],[1,2,3,4,5,6])
        self.assertEqual([x['opening_minute'] for x in out],[300,360,420,480,None,240])
        self.assertTrue(out[4]['research_needed'])
        self.assertEqual(out[0]['schedule_date'],'2026-12-14')

    def test_closed_day_rolls_forward_but_unknown_day_does_not_mean_closed(self):
        closed=row(1,'Eastern',weekly={'0':[],'1':[[420,1020]]})
        missing=row(2,'Eastern',weekly={'1':[[360,1020]]})
        all_day=row(3,'Eastern',weekly={'0':[[0,1440]]})
        out=schedules.select('mobile-priority',[all_day,missing,closed],NOW)
        self.assertEqual(out[0]['id'],1)
        self.assertEqual(out[0]['schedule_date'],'2026-12-15')
        self.assertTrue(all(x['research_needed'] for x in out[1:]))

    def test_summer_conversion_changes_with_us_clock_and_called_leads_leave(self):
        summer=datetime(2027,6,7,15,tzinfo=timezone.utc)
        lead=row(1,'Eastern')
        self.assertEqual(schedules.select('mobile-priority',[lead],summer)[0]['opening_minute'],240)
        lead['last_called_at']='2026-12-13T20:00:00Z'
        self.assertEqual(schedules.select('mobile-priority',[lead],NOW),[])

    def test_new_batch_is_first_in_other_matching_schedule_views(self):
        old=row(1,'Eastern',360,False);new=row(2,'Eastern',420)
        for kind in ['early-morning','morning']:
            self.assertEqual(schedules.select(kind,[old,new],NOW)[0]['id'],2)

if __name__=='__main__':unittest.main()
