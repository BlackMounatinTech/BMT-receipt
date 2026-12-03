"""Discovery prompts saved per prospect, with trade-specific follow-up questions."""
TRADES=['Excavation','Landscaping','Carpentry','Concrete']
COMMON=[
 ('goals',"Where would you like to be six months from now?\n\nFor example:\n• Add another full-time crew?\n• Increase annual revenue by 30–50%?\n• Keep the schedule booked four to six weeks ahead?\n• Take on more higher-value projects?"),
 ('ideal_jobs','What type of projects do you want to get more of? What is your bread and butter? And bread and butter can be defined as most profitable, easiest for your crew to fulfill, or just your overall preferred work or target service for your company.'),
 ('project_value','What is a typical job worth, and what is the smallest project worth taking?'),
 ('capacity','How many additional jobs could your team realistically handle each month?'),
 ('service_area','Which cities or areas should we target, and how far will you travel?'),
 ('current_leads',"How do most new customers hear about you?\nFor example: word of mouth, Google, Facebook, or paid ads.\n\nWhich one brings you more of the types of projects you want?"),
 ('ad_history','What advertising have you tried, what did you spend, and what results did you get?'),
 ('lead_quality',"When someone asks for a quote, what do you need to know before deciding whether the job is worth going out to look at?\n\nIf needed, ask:\n• What details do you need about the work?\n• What’s your service area for those jobs?\n• Do you ask their budget before visiting?\n• Do you check when they want to start?"),
 ('follow_up','Who answers enquiries, how quickly can they respond, and who quotes the work?'),
 ('materials','Do you have completed-project photos, before-and-afters, videos, and customer reviews we can use?'),
 ('decision','Is anyone else involved in deciding who handles your advertising?')]
SPECIFIC={
 'Excavation': [('excavation_work','Which excavation jobs do you want more of? For example, clearing lots, building house pads, digging foundations or septic work.'),('excavation_equipment','What machines and crew would you put on those jobs? What size of job suits that setup?'),('excavation_constraints','Are there jobs you turn down because the machines cannot get in, the ground is unsuitable, hauling is too expensive or permits are missing?')],
 'Landscaping': [('landscape_work','Which landscaping projects do you want more of? For example, full yard renovations, patios, retaining walls or regular maintenance.'),('landscape_package','Which combination of work is most profitable and easiest for your crew? For example, a patio with steps, a retaining wall and planting.'),('landscape_constraints','Before you visit, do you need photos, rough yard measurements and a budget? Are there materials or types of work you do not take on?')],
 'Carpentry': [('carpentry_work','Which outdoor builds do you want more of: decks, fences, pergolas or gazebos? Are they mainly new builds or replacements?'),('carpentry_materials','What size and materials would make one of those jobs ideal for you? For example, a cedar fence or a composite deck.'),('carpentry_constraints','Before you quote, do you need rough measurements, photos and confirmation that an old deck or fence needs removing? Anything else that would rule a job out?')],
 'Concrete': [('concrete_work','Which concrete jobs do you want more of: driveways, patios, slabs, foundations or something else? Do they usually involve removing old concrete, a new pour or both?'),('concrete_size','What size, finish and minimum project price suit your crew best? For example, a two-car driveway or a stamped patio.'),('concrete_constraints','Before you quote, do you need rough measurements, photos and access for the truck or pump? Are there ground or drainage problems that would rule a job out?')]}
FOLLOW_UP=[
 ('fit','Based on what we’ve gone over, is getting more of your ideal projects something that would be valuable to you?'),
 ('concerns','Is there anything about this approach that you’re unsure about or that you don’t think would work for your company?'),
 ('growth_gap','If you keep doing what you’re doing now, do you think you’ll reach the goals you mentioned for the next three to six months? What would need to change?'),
 ('job_impact','If your crew took on the extra jobs from that example, what would that change for your company? Could your team deliver them?'),
 ('staying_same','If nothing changes, what do you think the next six to twelve months will look like? If competitors improve their advertising while you keep doing the same thing, could that put you further behind?'),
 ('objections','What would you need us to clear up before you felt comfortable moving forward?'),
 ('next_step','Okay, so would you like help getting more of your ideal projects?'),
 ('call_notes','Other call notes, concerns, promises and anything still unresolved')]
KEYS={'trade','budget',*(k for k,_ in COMMON),*(k for items in SPECIFIC.values() for k,_ in items),*(k for k,_ in FOLLOW_UP)}
def definition():return dict(trades=TRADES,common=COMMON,specific=SPECIFIC,follow_up=FOLLOW_UP)
def validate(value):
 if not isinstance(value,dict) or set(value)-KEYS:raise ValueError('Check the sales-call answers.')
 if any(not isinstance(v,str) or len(v)>5000 for v in value.values()):raise ValueError('Keep each answer under 5,000 characters.')
 if value.get('trade','') not in ['',*TRADES]:raise ValueError('Choose a contractor type.')
 return {k:v.strip() for k,v in value.items()}
