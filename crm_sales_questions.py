"""One discovery sequence per prospect, with backward-compatible saved answer keys."""
TRADES=['Excavation','Landscaping','Carpentry','Concrete']
COMMON=[
    ('decision', 'Is anyone else involved in deciding who handles your advertising?\nIf there is: Would it be useful to have them join us?'),
    ('current_leads', 'How do most new customers hear about you?\nIf needed: Word of mouth, Google, Facebook, or paid ads?\nThink about the last job you’d happily do again. How did that customer find you?'),
    ('ad_history', 'What advertising are you doing now, or have you tried before?\nIf they have tried it: What did you try? Roughly what did you spend? What results did you get?\nIf they mention a campaign: Can you walk me through one enquiry it brought in, from the first message to what happened with the quote?'),
    ('goals', 'Where would you like to be six months from now?\nIf they want examples:\nAdd another full-time crew?\nIncrease annual revenue by 30–50%?\nKeep the schedule booked four to six weeks ahead?\nTake on more higher-value projects?\nIf the goal is broad: What would that look like in completed jobs each month?'),
    ('ideal_jobs', 'What types of projects would you like more of?\nIf needed: Which are most profitable, or easiest for your team to deliver?'),
    ('project_value', 'What is a typical job worth?\nAnd what is the smallest job you would normally take on?\nRoughly what does one of those jobs leave you after materials, labour and the other direct costs?'),
    ('capacity', 'How many extra jobs could you comfortably take on each month?\nIf timing is unclear: When would you actually want those new enquiries coming in?\nThinking about your last few quotes for that kind of work, how many turned into jobs?'),
    ('service_area', 'Where would you most like to get those jobs?\nIf needed: How far are you happy to travel?'),
    ('lead_quality', 'When someone calls for a quote, what do you want to know before you drive out to look at the job?\nOnly fill in what is missing: The work, the area, their budget, and when they want to start.\nIf they mention poor leads: What were people asking for that made them a poor fit?'),
    ('declined_work', 'Do you ever turn down work for any reason?\nCan you give me a few examples?'),
    ('follow_up', 'When a new enquiry comes in, who follows up with them?\nHow quickly can they get back to the customer?'),
    ('materials', 'Do you have at least eight high-quality, high-resolution photos of your work that we could use in the ads?'),
]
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
EXTRA_LABELS={
    'opening_notes':'Opening notes', 'confirmed_priorities':'Confirmed priorities',
    'campaign_reaction':'Reaction to the campaign', 'price_reaction':'Reaction to the price',
    'objection_notes':'Objections and questions', 'outcome_notes':'Agreed outcome',
    'job_low':'Low job value (USD)', 'job_high':'High job value (USD)',
    'job_count':'Illustrative jobs won', 'job_contribution':'Contribution per job (USD)',
    'renewal_budget':'Later Meta budget per 30 days (USD)',
}
KEYS={'trade','budget',*EXTRA_LABELS,*LEGACY_KEYS,*(k for k,_ in COMMON),*(k for k,_ in FOLLOW_UP)}
def definition():return dict(trades=TRADES,common=COMMON,specific=SPECIFIC,follow_up=FOLLOW_UP,extra_labels=EXTRA_LABELS)
def validate(value):
 if not isinstance(value,dict) or set(value)-KEYS:raise ValueError('Check the sales-call answers.')
 if any(not isinstance(v,str) or len(v)>5000 for v in value.values()):raise ValueError('Keep each answer under 5,000 characters.')
 if value.get('trade','') not in ['',*TRADES]:raise ValueError('Choose a contractor type.')
 return {k:v.strip() for k,v in value.items()}
