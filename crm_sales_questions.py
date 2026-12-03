"""One discovery sequence per prospect, with backward-compatible saved answer keys."""
TRADES=['Excavation','Landscaping','Carpentry','Concrete']
COMMON=[
 ('goals',"Where would you like to be six months from now?\n\nFor example:\n• Add another full-time crew?\n• Increase annual revenue by 30–50%?\n• Keep the schedule booked four to six weeks ahead?\n• Take on more higher-value projects?"),
 ('ideal_jobs','What types of projects would you like more of?\n\nIf needed, ask:\n• Which jobs are most profitable?\n• Which are easiest for your team to deliver?\n• Which would you most like to focus on?'),
 ('project_value','What is a typical job worth?\n(And what is the smallest job you would normally take on?)'),
 ('capacity','How many extra jobs could you comfortably take on each month?'),
 ('service_area','Where would you most like to get those jobs?\n(How far are you happy to travel?)'),
 ('current_leads',"How do most new customers hear about you?\nFor example: word of mouth, Google, Facebook, or paid ads.\n\nWhich one brings you more of the types of projects you want?"),
 ('ad_history','What advertising are you doing now, or have you tried before?\n\nIf you have tried it:\n• What did you try?\n• Roughly what did you spend?\n• What results did you get?'),
 ('lead_quality',"When someone asks for a quote, what do you need to know before deciding whether the job is worth going out to look at?\n\nIf needed, ask:\n• What details do you need about the work?\n• What’s your service area for those jobs?\n• Do you ask their budget before visiting?\n• Do you check when they want to start?"),
 ('declined_work','Do you ever turn down work for any reason?\n(Can you give me a few examples?)'),
 ('follow_up','When a new enquiry comes in, who follows up with them?\nHow quickly can they get back to the customer?'),
 ('materials','Do you have at least eight high-quality, high-resolution photos of your work that we could use in the ads?'),
 ('decision','Is anyone else involved in deciding who handles your advertising?')]
# All trades use one marketing discovery sequence. Historical field keys remain
# valid so reopening or saving an older meeting does not erase its answers.
SPECIFIC={trade:[] for trade in TRADES}
FOLLOW_UP=[
 ('fit','How does this approach sound for your business?'),
 ('concerns','What questions or concerns do you have?'),
 ('objections','What would you need us to clear up before you decide?'),
 ('next_step','Would you like to move forward?'),
 ('call_notes','Other call notes or anything still unresolved')]
LEGACY_KEYS={'excavation_work','excavation_equipment','excavation_constraints','landscape_work','landscape_package','landscape_constraints','carpentry_work','carpentry_materials','carpentry_constraints','concrete_work','concrete_size','concrete_constraints','growth_gap','job_impact','staying_same'}
KEYS={'trade','budget',*LEGACY_KEYS,*(k for k,_ in COMMON),*(k for k,_ in FOLLOW_UP)}
def definition():return dict(trades=TRADES,common=COMMON,specific=SPECIFIC,follow_up=FOLLOW_UP)
def validate(value):
 if not isinstance(value,dict) or set(value)-KEYS:raise ValueError('Check the sales-call answers.')
 if any(not isinstance(v,str) or len(v)>5000 for v in value.values()):raise ValueError('Keep each answer under 5,000 characters.')
 if value.get('trade','') not in ['',*TRADES]:raise ValueError('Choose a contractor type.')
 return {k:v.strip() for k,v in value.items()}
