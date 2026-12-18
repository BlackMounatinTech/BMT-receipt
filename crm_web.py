"""Small, plain CRM. Shares the existing lead database and disk."""
import os
import json
import secrets
import hmac
import sqlite3
from datetime import date
from flask import Flask, jsonify, render_template, request, session, send_file, send_from_directory, abort, redirect
import crm_store as store

def session_secret():
    configured=os.environ.get('CRM_SESSION_SECRET')
    if configured:return configured
    if not os.environ.get('RENDER'):return secrets.token_hex(32)
    # The existing persistent disk keeps signed owner sessions valid across deploys.
    with store.connect() as con:
        con.execute('CREATE TABLE IF NOT EXISTS crm_runtime_settings (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
        con.execute('INSERT OR IGNORE INTO crm_runtime_settings VALUES (?,?)',('session_secret',secrets.token_hex(32)))
        return con.execute("SELECT value FROM crm_runtime_settings WHERE key='session_secret'").fetchone()[0]

app = Flask(__name__, template_folder='crm_templates', static_folder='crm_static', static_url_path='/crm-assets')
app.secret_key = session_secret()
app.config.update(MAX_CONTENT_LENGTH=5_000_000, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE='Strict', SESSION_COOKIE_SECURE=bool(os.environ.get('RENDER')),
                  SESSION_COOKIE_NAME='bmt_crm')

@app.errorhandler(sqlite3.OperationalError)
def database_error(exc):
    if 'locked' not in str(exc).lower() and 'busy' not in str(exc).lower():
        raise exc
    app.logger.warning('CRM database busy on %s',request.path,exc_info=True)
    return jsonify(error='CRM is busy. Keep your current company and try again in a moment.'),503,{'Retry-After':'1'}


@app.before_request
def protect():
    if request.method in ('POST', 'PATCH') and request.endpoint != 'trades.prospect_signup':
        token=session.get('csrf')
        if not token or not hmac.compare_digest(request.headers.get('X-CSRF-Token', ''), token):
            return jsonify(error='Refresh the page and try again.'), 403

@app.before_request
def protect_email_research_contact():
    # These routes address CRM leads by ID. Research-only profiles become shared
    # when a company moves into a sales stage through a real handoff.
    if not request.view_args or not request.path.startswith(('/api/leads/', '/api/calling/', '/api/followups/',
            '/api/customers/', '/api/outreach-inbox/', '/sales-presentation/')):
        return
    lead_id = request.view_args.get('lead_id', request.view_args.get('n'))
    if lead_id is None or outreach_operator():
        return
    with store.connect() as con:
        private = con.execute("SELECT 1 FROM crm_leads WHERE id=? AND stage='Email research'", (lead_id,)).fetchone()
    if private:
        return jsonify(error='Lead not found.'), 404


@app.after_request
def headers(response):
    if request.path.startswith('/booking-overview/assets/') and response.status_code in (200, 206, 304):
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response
    response.headers['Cache-Control'] = ('public, max-age=86400, immutable'
        if request.path.startswith('/crm-assets/') and request.args.get('v') and request.path.endswith(('.js','.css'))
        else 'no-store')
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response

@app.get('/')
def index():
    session.setdefault('csrf', secrets.token_hex(24))
    return render_template('crm.html', csrf=session['csrf'], roadmap=roadmap_snapshot())

@app.get('/crm-assets/audio/the-story.m4a')
@app.get('/crm-assets/story_audio.js')
def retired_story_assets():
    # The personal narrative has moved out of the employee CRM. Keep old URLs
    # unavailable even if an old asset accidentally returns to the checkout.
    return '', 410


@app.get('/healthz')
def health():
    return {'status': 'ok'}

@app.get('/booking-overview')
def booking_overview():
    return redirect('https://blackmountaintech.ca/booking-overview/', code=302)

@app.get('/booking-overview/assets/<filename>')
def booking_overview_asset(filename):
    from pathlib import Path
    if filename not in {'booking-overview-20261214.mp4', 'booking-overview-20261214.jpg'}:
        abort(404)
    return send_from_directory(Path(__file__).with_name('booking_assets'), filename, conditional=True)

@app.get('/closer-hiring')
def closer_hiring():
    return render_template('hiring/interview.html')

@app.get('/closer-questionnaire')
def closer_questionnaire():
    return render_template('hiring/questionnaire.html')

@app.get('/sales-presentation')
@app.get('/sales-presentation/<int:lead_id>')
def sales_presentation_page(lead_id=None):
    from crm_sales_presentation import web_presentation
    try:presentation=web_presentation(lead_id)
    except LookupError as e:return jsonify(error=str(e)),404
    except ValueError as e:return jsonify(error=str(e)),400
    return render_template('sales_presentation.html', presentation=presentation)

@app.get('/sales-presentation/assets/<path:filename>')
def sales_presentation_asset(filename):
    from crm_sales_presentation import ASSETS, WEB_ASSETS
    # Only presentation-curated images are served, never the evidence ledgers,
    # internal exports, or arbitrary files from this directory.
    if filename not in WEB_ASSETS or '/' in filename or '\\' in filename:abort(404)
    return send_from_directory(ASSETS,filename)

@app.get('/api/sales-presentation')
def sales_presentation():
    if request.args.get('download')!='1':return redirect('/sales-presentation')
    from crm_sales_presentation import BASE
    return send_file(BASE,mimetype='application/pdf',download_name='BMT Advertising Sales Presentation.pdf',as_attachment=request.args.get('download')=='1')

@app.get('/api/leads/<int:lead_id>/sales-presentation')
def company_sales_presentation(lead_id):
    from crm_sales_presentation import personalized
    try:
        if request.args.get('download')!='1':
            from crm_presentation_data import eligible
            eligible(lead_id)
            return redirect(f'/sales-presentation/{lead_id}')
        return send_file(personalized(lead_id),mimetype='application/pdf',download_name='BMT Advertising Company Presentation.pdf',as_attachment=True)
    except LookupError as e:return jsonify(error=str(e)),404
    except ValueError as e:return jsonify(error=str(e)),400

@app.route('/api/leads/<int:lead_id>/presentation-data',methods=['GET','POST'])
def presentation_data(lead_id):
    import crm_presentation_data as presentation
    try:return jsonify(presentation.read(lead_id) if request.method=='GET' else presentation.save(lead_id,request.get_json(silent=True)))
    except LookupError as e:return jsonify(error=str(e)),404
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/leads/<int:lead_id>/presentation-photos')
def presentation_photo_add(lead_id):
    import crm_presentation_data as presentation
    try:
        p=request.get_json(silent=True)
        if isinstance(p,dict) and p.get('op') in ('remove','select'):
            return jsonify((presentation.remove_photo if p['op']=='remove' else presentation.select_photo)(lead_id,p.get('id')))
        return jsonify(presentation.add_photo(lead_id,p))
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/api/leads/<int:lead_id>/presentation-photos/<photo_id>')
def presentation_photo_image(lead_id,photo_id):
    import crm_presentation_data as presentation
    try:return send_file(presentation.photo(lead_id,photo_id),mimetype='image/jpeg')
    except LookupError as e:return jsonify(error=str(e)),404
    except ValueError as e:return jsonify(error=str(e)),400

@app.get('/api/followups')
def followup_queue():
    import crm_followups
    return jsonify(leads=crm_followups.rows())

@app.post('/api/followups/<int:lead_id>')
def followup_update(lead_id):
    import crm_followups
    try:return jsonify(crm_followups.update(lead_id,request.get_json(silent=True)))
    except LookupError as e:return jsonify(error=str(e)),404
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/api/leads')
def leads():
    try:return jsonify(leads=store.list_leads(request.args.get('view')))
    except ValueError as exc:return jsonify(error=str(exc)),400

@app.route('/api/leads/<int:n>/sales-call',methods=['GET','POST'])
def sales_call_facts(n):
    import crm_sales_call
    try:
        return jsonify(crm_sales_call.read(n) if request.method=='GET' else crm_sales_call.save(n,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.route('/api/leads/<int:n>/sales-call/meetings',methods=['GET','POST'])
def sales_call_meetings(n):
    import crm_sales_call
    try:
        if request.method=='GET':return jsonify(meetings=crm_sales_call.read(n)['meetings'])
        return jsonify(crm_sales_call.save_meeting(n,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/api/leads/<int:n>/sales-call/meetings/<meeting_id>')
def sales_call_saved_meeting(n,meeting_id):
    import crm_sales_call
    try:return jsonify(crm_sales_call.read_meeting(n,meeting_id))
    except LookupError as e:return jsonify(error=str(e)),404

@app.get('/api/leads/<int:n>/sales-call/meetings/discarded')
def sales_call_discarded_meetings(n):
    import crm_sales_call
    try:return jsonify(discarded_meetings=crm_sales_call.discarded_meetings(n))
    except LookupError as e:return jsonify(error=str(e)),404

@app.get('/api/leads/<int:n>/sales-call/meetings/discarded/<meeting_id>')
def sales_call_discarded_meeting(n,meeting_id):
    import crm_sales_call
    try:return jsonify(crm_sales_call.read_discarded_meeting(n,meeting_id))
    except LookupError as e:return jsonify(error=str(e)),404

@app.post('/api/leads/<int:n>/sales-call/meetings/<meeting_id>/discard')
def sales_call_discard_meeting(n,meeting_id):
    import crm_sales_call
    try:return jsonify(crm_sales_call.discard_meeting(n,meeting_id,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/leads/<int:n>/sales-call/meetings/<meeting_id>/restore')
def sales_call_restore_meeting(n,meeting_id):
    import crm_sales_call
    try:return jsonify(crm_sales_call.restore_meeting(n,meeting_id,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.route('/api/leads/<int:n>/sales-close',methods=['GET','POST'])
def sales_close_record(n):
    import crm_sales_close as close
    try:return jsonify(close.read(n) if request.method=='GET' else close.save(n,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.route('/api/leads/<int:n>/sales-close/email/<kind>',methods=['GET','POST'])
def sales_close_email(n,kind):
    import crm_sales_close as close
    try:return jsonify(close.preview(n,kind) if request.method=='GET' else close.send(n,kind,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/leads/<int:n>/sales-close/payment')
def sales_close_payment(n):
    import crm_sales_close as close
    try:return jsonify(close.confirm_payment(n,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/leads/<int:n>/sales-close/book')
def sales_close_book(n):
    import crm_sales_close as close
    try:return jsonify(close.book(n,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.route('/api/leads/<int:n>/sales-close/document/<kind>',methods=['GET','POST'])
def sales_close_document(n,kind):
    import crm_sales_close as close
    try:
        if request.method=='GET':
            import io
            doc=close.document(n,kind)
            return send_file(io.BytesIO(doc['body']),mimetype=doc.get('mime','application/pdf'),download_name=doc['filename'],as_attachment=True)
        file=request.files.get('file')
        if not file:raise ValueError('Choose a PDF file.')
        return jsonify(close.upload(n,kind,file))
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.post('/api/leads/<int:n>/sales-close/abandon-booking')
def abandon_sales_onboarding(n):
    import crm_sales_close as close
    try:return jsonify(close.abandon_booking(n,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/api/sales-close/appointments')
def sales_onboarding_appointments():
    from crm_sales_close import appointments
    return jsonify(appointments=appointments())

@app.route('/api/leads/<int:n>/booked-research',methods=['GET','POST'])
def booked_company_research(n):
    import crm_booked_research as research
    try:return jsonify(research.status(n) if request.method=='GET' else research.request(n))
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.route('/api/leads/<int:n>/booking-research',methods=['GET','POST'])
def booking_company_research(n):
    import crm_booked_research as research
    try:
        booking=research.booking_inputs(request.args.get('project',''),request.args.get('area',''))
        fn=research.status if request.method=='GET' else research.request
        return jsonify(fn(n,booking=booking))
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/api/leads/<int:n>/booking-research/photos/<photo_id>')
def booking_research_photo(n,photo_id):
    from crm_presentation_data import photo
    try:return send_file(photo(n,photo_id,for_booking=True),mimetype='image/jpeg')
    except LookupError as e:return jsonify(error=str(e)),404
    except ValueError as e:return jsonify(error=str(e)),400

def booked_research_operator():
    import hashlib
    from pathlib import Path
    expected=app.config.get('BOOKED_RESEARCH_WORKER_HASH')
    if expected is None:
        path=Path(__file__).with_name('crm_booked_research_worker.sha256')
        expected=path.read_text().strip() if path.exists() else ''
    supplied=request.headers.get('X-BMT-Research-Key','')
    return bool(expected and supplied and hmac.compare_digest(hashlib.sha256(supplied.encode()).hexdigest(),expected))

@app.post('/api/booked-research/worker')
def booked_research_worker():
    if not booked_research_operator():return jsonify(error='Connect the booked-prospect research worker first.'),403
    import crm_booked_research as research
    try:return jsonify(research.worker(request.get_json(silent=True)))
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/sales-call/test')
def sales_call_test():
    from crm_sales_call import test_prospect
    return jsonify(test_prospect())

@app.post('/api/sales-call/ryan-test')
def sales_call_ryan_test():
    from crm_sales_call import ryan_test_prospect
    return jsonify(ryan_test_prospect())

@app.get('/api/sales-call/questions')
def sales_questions():
    from crm_sales_questions import definition
    return jsonify(definition())


@app.get('/api/onboarding/fields')
def onboarding_fields():
    from crm_onboarding import FIELDS
    return jsonify(fields=FIELDS)

@app.get('/api/customers')
def customers_list():
    import crm_customers
    return jsonify(customers=crm_customers.list_customers())


@app.route('/api/employees', methods=['GET','POST'])
def employees_list():
    import crm_employees
    try:
        if request.method=='GET':return jsonify(crm_employees.snapshot())
        p=request.get_json(silent=True)
        if not isinstance(p,dict):raise ValueError('Provide the candidate details.')
        if recruiting_worker() and (p.get('role')!='setter' or p.get('stage')!='Sourced'):
            return jsonify(error='The recruiting worker can only add sourced setter candidates.'),403
        return jsonify(candidate=crm_employees.create(p)),201
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.route('/api/employees/<int:n>', methods=['GET','PATCH'])
def employee_candidate(n):
    import crm_employees
    try:
        if request.method=='GET':
            candidate=crm_employees.get(n)
            if candidate is None:raise LookupError('Candidate not found.')
        else:
            p=request.get_json(silent=True)
            if not isinstance(p,dict):raise ValueError('Provide the candidate details.')
            if recruiting_worker() and any(key in p for key in ('stage','role')):
                return jsonify(error='Candidate decisions require Michael; the worker may update contact details only.'),403
            candidate=crm_employees.update(n,p)
        return jsonify(candidate=candidate)
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.post('/api/employees/<int:n>/activities')
def employee_activity(n):
    import crm_employees
    try:
        p=request.get_json(silent=True)
        if not isinstance(p,dict):raise ValueError('Provide the activity details.')
        return jsonify(candidate=crm_employees.add_activity(n,p))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.post('/api/employees/templates/<role>')
def employee_template(role):
    import crm_employees
    try:
        p=request.get_json(silent=True)
        if not isinstance(p,dict):raise ValueError('Provide the outreach message.')
        return jsonify(templates=crm_employees.save_template(role,p))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.get('/api/employees/recruiting/settings')
def employee_recruiting_settings():
    import crm_setter_recruiting as recruiting
    data=recruiting.snapshot()
    data['settings']['connections']=data['connections']
    try:
        import crm_setter_automation
        data['automation']=crm_setter_automation.snapshot()
        data['settings']['automation']=data['automation']
    except ImportError:
        data['settings']['automation']={'enabled':False,'running':False,'worker_state':'Recruiting worker not connected'}
    return jsonify(data)


@app.get('/api/employees/recruiting/slots')
def employee_recruiting_slots():
    import crm_setter_recruiting as recruiting
    try:return jsonify(recruiting.available_slots(request.args.get('date','')))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError,OverflowError) as e:return jsonify(error=str(e)),400


@app.get('/api/employees/<int:n>/recruiting')
def employee_recruiting_profile(n):
    import crm_setter_recruiting as recruiting
    try:return jsonify(workflow=recruiting.candidate_workflow(n))
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.post('/api/employees/<int:n>/recruiting/<action>')
def employee_recruiting_action(n,action):
    import crm_setter_recruiting as recruiting
    try:
        methods={'screening':recruiting.save_screening,'discovery':recruiting.save_discovery,
                 'trial':recruiting.save_trial,'discovery-booking':recruiting.book_discovery}
        if action not in methods:raise LookupError('Recruiting action not found.')
        if recruiting_worker() and action in ('discovery','trial'):
            return jsonify(error='Michael records discovery decisions and trial hours.'),403
        p=request.get_json(silent=True)
        if not isinstance(p,dict):raise ValueError('Provide the recruiting details.')
        return jsonify(workflow=methods[action](n,p))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


def recruiting_owner():
    import hashlib
    from pathlib import Path
    if session.get('outreach_operator'):return True
    path=Path(__file__).with_name('crm_setter_owner.sha256')
    expected=app.config.get('SETTER_OWNER_HASH') or (path.read_text().strip() if path.exists() else '')
    supplied=request.headers.get('X-BMT-Recruiting-Control','')
    return bool(expected and supplied and hmac.compare_digest(hashlib.sha256(supplied.encode()).hexdigest(),expected))


def recruiting_worker():
    return bool(request.headers.get('X-BMT-Outreach-Key')) and outreach_operator() and not recruiting_owner()


@app.route('/api/employees/recruiting/automation',methods=['GET','POST'])
def employee_recruiting_automation():
    import crm_setter_automation as automation
    owner=recruiting_owner();operator=owner or outreach_operator()
    if request.method=='GET':return jsonify(automation.snapshot(operator=operator))
    if not operator:return jsonify(error='Connect the recruiting worker before changing automation.'),403
    p=request.get_json(silent=True)
    if not isinstance(p,dict):return jsonify(error='Provide a recruiting automation action.'),400
    if p.get('op') in ('toggle','import-confirmed','review-delivery') and not owner:
        return jsonify(error='Only Michael’s recruiting controls can change this setting or review delivery.'),403
    try:return jsonify(automation.act(p,owner=owner))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.route('/api/customers/<int:n>', methods=['GET','POST'])
def customer_profile(n):
    import crm_customers
    try:
        if request.method=='GET':return jsonify(crm_customers.read(n))
        p=request.get_json(silent=True)
        if not isinstance(p,dict):raise ValueError('Provide the profile details.')
        return jsonify(crm_customers.save(n,p))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/leads/<int:n>/confirm-sale')
def customer_confirm_sale(n):
    import crm_customers
    try:
        p=request.get_json(silent=True)
        if not isinstance(p,dict):raise ValueError('Provide the purchase confirmation.')
        return jsonify(crm_customers.confirm_sale(n,p))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/customers/<int:n>/documents')
def customer_document_upload(n):
    import crm_customers
    try:
        upload=request.files.get('file')
        if not upload:raise ValueError('Choose a document.')
        return jsonify(crm_customers.attach(n,request.form.get('kind'),upload))
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/api/customers/<int:n>/documents/<int:doc_id>')
def customer_document_download(n,doc_id):
    import crm_customers
    from flask import send_file
    from io import BytesIO
    try:
        d=crm_customers.document(n,doc_id)
        return send_file(BytesIO(d['body']),mimetype=d['mime'],as_attachment=True,download_name=d['filename'])
    except LookupError as e:return jsonify(error=str(e)),404
    except ValueError as e:return jsonify(error=str(e)),400

@app.route('/api/leads/<int:n>/onboarding', methods=['GET','POST'])
def onboarding_record(n):
    import crm_onboarding
    try:
        if request.method=='GET': return jsonify(crm_onboarding.read(n))
        p=request.get_json(silent=True)
        if not isinstance(p,dict): raise ValueError('Provide the worksheet answers.')
        return jsonify(crm_onboarding.save(n,p))
    except store.Conflict as e: return jsonify(error=str(e)),409
    except LookupError as e: return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e: return jsonify(error=str(e)),400

@app.get('/api/outreach-inbox')
def outreach_inbox():
    import crm_outreach_inbox
    return jsonify(crm_outreach_inbox.snapshot(outreach_operator(),compact=request.args.get('compact')=='1'))

@app.get('/api/outreach-inbox/<int:n>')
def outreach_conversation(n):
    import crm_outreach_inbox
    rows=crm_outreach_inbox.snapshot(lead_id=n)['conversations']
    return (jsonify(conversation=rows[0]) if rows else (jsonify(error='Conversation not found.'),404))

@app.post('/api/outreach-inbox/<int:n>/call-list')
def outreach_call_list(n):
    import crm_outreach_inbox
    try:return jsonify(crm_outreach_inbox.push_to_call_list(n,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/outreach-inbox/<int:n>/read')
def outreach_read(n):
    import crm_outreach_inbox
    try:
        p=request.get_json(silent=True) or {}
        if not isinstance(p,dict):raise ValueError('Provide the displayed reply sequence.')
        crm_outreach_inbox.mark_read(n,p.get('sequence'))
        return jsonify(ok=True)
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/outreach-inbox/<int:n>/manual-reply')
def outreach_manual_reply(n):
    import crm_outreach_inbox
    try:return jsonify(crm_outreach_inbox.record_manual_reply(n,request.get_json(silent=True)))
    except LookupError as e:return jsonify(error=str(e)),404
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/api/leads/<int:n>/notes')
def notes(n):
    return jsonify(notes=store.notes_for(n))

@app.post('/api/leads/<int:n>/seen')
def seen(n):
    store.mark_seen(n, 'Closer')
    return {'ok': True}

def payload():
    p = request.get_json(silent=True)
    if not isinstance(p, dict):
        raise ValueError('Please fill in the lead details.')
    fields = ['company', 'contact', 'phone', 'email', 'need', 'note', 'status', 'call_time', 'call_zone', 'zoom_url','booking_phone',
              'instagram', 'location', 'stage', 'contact_method', 'contact_account']
    for key in fields:
        if key in ('call_time', 'call_zone') and p.get(key) is None:
            continue
        if key in p and (not isinstance(p[key], str) or len(p[key]) > 10000):
            raise ValueError('Please check the lead details.')
    for key in ['follow_up', 'call_date']:
        if p.get(key):
            date.fromisoformat(p[key])
    if 'prospect_tier' in p:
        value=p['prospect_tier']
        if isinstance(value,str) and value in ('1','2'):value=int(value)
        p['prospect_tier']=store.valid_prospect_tier(value)
    return p

@app.post('/api/leads')
def add():
    try:
        p = payload()
        n = store.add_lead(p.get('company', ''), p.get('contact', ''), p.get('phone', ''),
                           p.get('email', ''), p.get('need', ''), p.get('follow_up') or None, is_test=p.get('is_test',False),prospect_tier=p.get('prospect_tier',2),
                           **{k:p.get(k,'Prospect' if k=='stage' else '') for k in
                              ['instagram','location','stage','contact_method','contact_account','last_contacted_at']})
        return jsonify(id=n), 201
    except (ValueError, TypeError):
        return jsonify(error='Add a company and a phone number, email or valid Instagram profile. Check any dates.'), 400

@app.post('/api/outreach/import-instagram')
def import_instagram():
    try:
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            raise ValueError('Provide confirmed contact records.')
        return jsonify(store.import_instagram_contacts(data.get('records')))
    except (ValueError, TypeError) as e:
        return jsonify(error=str(e)), 400

@app.get('/api/leads/<int:n>')
def lead_details(n):
    lead=store.get_lead(n)
    return (jsonify(lead=lead),200) if lead else (jsonify(error='Company not found.'),404)


@app.patch('/api/leads/<int:n>')
def update(n):
    try:
        p = payload()
        if type(p.get('revision')) is not int:
            raise ValueError('Refresh this lead before saving.')
        fields = dict(**{k: p.get(k, '') for k in ['company', 'contact', 'phone', 'email', 'need', 'status']},
                          follow_up=p.get('follow_up') or None, call_date=p.get('call_date') or None,
                          call_time=p.get('call_time') or None, call_zone=p.get('call_zone') or None,
                          note=p.get('note', ''), author='Closer' if p.get('author') == 'Closer' else 'Michael', zoom_url=p.get('zoom_url'),
                          **{k:p.get(k) for k in ['instagram','location','stage','contact_method','contact_account','last_contacted_at','prospect_tier']})
        if 'booking_phone' in p:
            fields['booking_phone'] = p['booking_phone']
        if fields['status']=='Call booked' and (fields['call_date'] or fields['call_time'] or fields['call_zone']):
            from crm_company_timezone import resolve, label_for
            previous = store.get_lead(n)
            if previous is None:
                return jsonify(error='Lead not found.'),404
            existing_meeting = previous['status']=='Call booked' or previous['meeting_followup_reason'] in ('no_show','reschedule_pending')
            if existing_meeting and previous['call_zone']:
                zone = previous['call_zone']
            else:
                company = {**previous, 'location':fields['location'] or previous['location']}
                zone = label_for(resolve(company))
            if not zone:
                raise ValueError('Use Gather Information to verify the business location before booking.')
            if fields['call_zone'] and fields['call_zone'] != zone:
                raise store.Conflict('The appointment time zone has changed. Reopen the meeting and check the local time.')
            fields['call_zone'] = zone
        from crm_booking import reschedule_connected
        rescheduled = reschedule_connected(n,p['revision'],fields)
        if not rescheduled:
            store.update_lead(n,p['revision'],**fields)
        return {'ok': True, 'rescheduled': rescheduled, 'lead':store.get_lead(n)}
    except store.Conflict as e:
        return jsonify(error=str(e)), 409
    except (ValueError, TypeError) as e:
        return jsonify(error=str(e)), 400

@app.post('/api/leads/<int:n>/followup-complete')
def complete_prospect_followup(n):
    try:
        p=request.get_json(silent=True)
        if not isinstance(p,dict):raise ValueError('Provide the current prospect revision.')
        return jsonify(ok=True,lead=store.complete_followup(n,p.get('revision')))
    except LookupError as e:return jsonify(error=str(e)),404
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/leads/<int:n>/meeting-followup')
def return_meeting_to_followup(n):
    try:
        p=request.get_json(silent=True)
        if not isinstance(p,dict):raise ValueError('Provide the meeting follow-up details.')
        tier=p.get('prospect_tier',p.get('tier'))
        if isinstance(tier,str) and tier in ('1','2'):tier=int(tier)
        lead=store.meeting_followup(n,p.get('revision'),p.get('reason'),tier,p.get('follow_up'))
        return jsonify(ok=True,lead=lead)
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/api/leads/<int:n>/appointment-email')
def appointment_email(n):
    from crm_appointments import preview, messages_table
    kind = request.args.get('kind','confirmation')
    if kind not in ('confirmation','reminder'):
        return jsonify(error='Choose a confirmation or reminder.'),400
    try:
        with store.connect() as con:
            from crm_booking import ensure_schedule_ready
            row = con.execute("SELECT * FROM crm_leads WHERE id=? AND stage!='Archived'",(n,)).fetchone()
            if not row:
                return jsonify(error='Lead not found.'),404
            lead = dict(row)
            ensure_schedule_ready(con,n)
            messages_table(con)
            messages=[dict(row) for row in con.execute('SELECT kind,state,updated_at FROM crm_appointment_messages WHERE lead_id=? AND booking_version=?',(n,lead['booking_version']))]
            states={row['kind']:row['state'] for row in messages}
            message = preview(lead,kind,con=con)
        from datetime import datetime,timedelta,timezone
        can_review={row['kind']:row['state']=='failed' or row['state']=='sending' and datetime.fromisoformat(row['updated_at'])<=datetime.now(timezone.utc)-timedelta(minutes=5) for row in messages}
        return jsonify(**message,version=lead['booking_version'],sent_at=lead['confirmation_sent_at'],confirmed_at=lead['confirmed_at'],reminder_sent_at=lead['reminder_sent_at'],send_states=states,can_review_delivery=can_review)
    except ValueError as e:
        return jsonify(error=str(e)),400

@app.post('/api/leads/<int:n>/appointment-email')
def send_appointment_email(n):
    from crm_appointments import send
    p = request.get_json(silent=True) or {}
    try:
        kind='reminder' if p.get('kind') == 'reminder' else 'confirmation'
        return send(n,p.get('version'),kind=kind,retry=p.get('retry') is True,reviewed_sent_mail=p.get('reviewed_sent_mail') is True)
    except store.Conflict as e:
        return jsonify(error=str(e)),409
    except ValueError as e:
        return jsonify(error=str(e)),400

@app.post('/api/leads/<int:n>/booking-email')
def correct_booking_email(n):
    import crm_booking
    p=request.get_json(silent=True) or {}
    try:
        if not isinstance(p,dict) or type(p.get('version')) is not int:
            raise ValueError('Reopen this appointment before correcting its email.')
        return jsonify(crm_booking.correct_email(n,p['version'],p.get('email'),reviewed_sent_mail=p.get('reviewed_sent_mail') is True))
    except store.Conflict as e:
        return jsonify(error=str(e)),409
    except ValueError as e:
        return jsonify(error=str(e)),400


@app.post('/api/leads/<int:n>/appointment-email/review')
def review_appointment_delivery(n):
    from crm_appointments import review_delivery
    p=request.get_json(silent=True)
    try:
        if not isinstance(p,dict):raise ValueError('Review the existing email attempt first.')
        if p.get('kind','confirmation')=='confirmation':
            import crm_booking
            with store.connect() as con:
                crm_booking.schema(con)
                job=con.execute("SELECT id FROM crm_booking_jobs WHERE lead_id=? AND state IN ('confirmation_failed','sending_confirmation') ORDER BY updated_at DESC LIMIT 1",(n,)).fetchone()
            if job:
                result=crm_booking.review_confirmation(job['id'],p)
                return jsonify(**result,ok=True,delivered=p.get('delivered'))
        return jsonify(review_delivery(n,p.get('version'),p.get('kind','confirmation'),p.get('delivered'),p.get('proof')))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.post('/api/leads/<int:n>/confirm-appointment')
def confirm_appointment(n):
    p = request.get_json(silent=True) or {}
    with store.connect() as con:
        result=con.execute('UPDATE crm_leads SET confirmed_at=? WHERE id=? AND booking_version=? AND status=\'Call booked\' AND confirmation_sent_at IS NOT NULL', (store.now(),n,p.get('version')))
        if result.rowcount != 1:
            return jsonify(error='Send the confirmation first, or refresh if the appointment changed.'),409
    return {'ok':True}

@app.route('/api/calling/cursor',methods=['GET','POST'])
def call_cursor():
    import crm_call_cursor
    try:
        if request.method=='GET':return jsonify(crm_call_cursor.read(request.args.get('after',type=int)))
        return jsonify(crm_call_cursor.select(request.get_json(silent=True)))
    except store.Conflict as exc:return jsonify(error=str(exc)),409
    except (ValueError,TypeError) as exc:return jsonify(error=str(exc)),400


@app.get('/api/calling/lists')
def call_lists():
    import crm_calling
    return jsonify(lists=crm_calling.lists(summary_only=request.args.get('summary')=='1',include_hidden=request.args.get('view')=='all'))


@app.post('/api/calling/primary-list')
def set_primary_call_list():
    import crm_calling
    p=request.get_json(silent=True)
    try:return jsonify(crm_calling.set_primary_list(p.get('list_id') if isinstance(p,dict) else None))
    except (ValueError,TypeError) as exc:return jsonify(error=str(exc)),400


@app.post('/api/calling/archive')
def archive_calling_leads():
    import crm_calling
    try:return jsonify(crm_calling.archive_leads(request.get_json(silent=True)))
    except store.Conflict as exc:return jsonify(error=str(exc)),409
    except (ValueError,TypeError) as exc:return jsonify(error=str(exc)),400


@app.get('/api/calling/counts')
def call_counts():
    import crm_calling
    return jsonify(**crm_calling.call_counts(), **crm_calling.pipeline_counts())


@app.post('/api/calling/new-day')
def reset_call_day():
    import crm_calling
    return jsonify(**crm_calling.call_counts(reset=True), **crm_calling.pipeline_counts())


@app.get('/api/calling/lists/<list_id>')
def call_list(list_id):
    import crm_calling
    rows=crm_calling.items(list_id,uncalled_only=request.args.get('view')!='source')
    if request.args.get('booking')=='1':
        import crm_booking
        ids={lead['id'] for lead in rows}
        with store.connect() as con:
            crm_booking.schema(con)
            jobs={r['lead_id']:crm_booking.public_job(dict(r),con) for r in con.execute(
                "SELECT * FROM crm_booking_jobs WHERE state!='abandoned' ORDER BY updated_at") if r['lead_id'] in ids}
        for lead in rows:lead['booking_job']=jobs.get(lead['id'])
    return jsonify(leads=rows)


@app.post('/api/calling/lists/<list_id>/reconcile-uncalled')
def reconcile_uncalled_call_list(list_id):
    import crm_calling
    try:return jsonify(crm_calling.reconcile_uncalled_membership(list_id,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.post('/api/calling/lists/<list_id>/filter')
def filter_call_list(list_id):
    import crm_calling
    try:return jsonify(crm_calling.filter_list(list_id,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.post('/api/calling/import')
def import_call_sheet():
    import crm_calling
    try:
        file = request.files.get('file')
        if not file or not file.filename:
            raise ValueError('Choose a lead sheet.')
        result = crm_calling.import_list(request.form.get('name') or file.filename,
            crm_calling.rows_from_file(file),commit=request.form.get('commit')=='true',
            priority_schedule=request.form.get('priority_schedule',''))
        return jsonify(result)
    except (ValueError,UnicodeError,TypeError) as e:
        return jsonify(error=str(e)),400
    except Exception:
        app.logger.exception('Sheet import failed')
        return jsonify(error='Could not read that file. Export the lead tab as CSV and try again.'),400


@app.get('/api/calling/called')
def called_leads():
    import crm_calling
    return jsonify(leads=crm_calling.called())


@app.post('/api/calling/lists/<list_id>/<int:lead_id>/outcome')
def record_call(list_id,lead_id):
    import crm_calling
    try:
        p = request.get_json(silent=True) or {}
        cursor=crm_calling.outcome(list_id,lead_id,p.get('revision'),p.get('outcome'),p.get('note',''),p.get('follow_up'),shared=p if 'cursor_revision' in p else None)
        return dict(ok=True,**({'cursor':cursor} if cursor else {}))
    except store.Conflict as e:
        return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:
        return jsonify(error=str(e)),400


@app.post('/api/calling/leads/<int:lead_id>/favorite')
def favorite_call_lead(lead_id):
    import crm_calling
    try:
        return jsonify(crm_calling.favorite(lead_id,request.get_json(silent=True)))
    except store.Conflict as exc:
        return jsonify(error=str(exc)),409
    except LookupError as exc:
        return jsonify(error=str(exc)),404
    except (ValueError,TypeError) as exc:
        return jsonify(error=str(exc)),400


@app.post('/api/calling/leads/<int:lead_id>/notes')
def save_call_notes(lead_id):
    import crm_calling
    try:
        p=request.get_json(silent=True)
        if not isinstance(p,dict): raise ValueError('Add the call notes to save.')
        return jsonify(crm_calling.save_notes(lead_id,p.get('text'),p.get('version')))
    except store.Conflict as e:
        return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:
        return jsonify(error=str(e)),400


@app.post('/api/calling/leads/<int:lead_id>/research')
def save_lead_research(lead_id):
    import crm_research
    p = request.get_json(silent=True)
    if not isinstance(p, dict):
        return jsonify(error='Provide the lead research.'),400
    try:
        return jsonify(crm_research.save(lead_id,p.get('revision'),p.get('need'),
                                        p.get('website',''),p.get('business_hours',{})))
    except store.Conflict as e:
        return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:
        return jsonify(error=str(e)),400


@app.post('/api/leads/<int:lead_id>/hours')
def save_company_hours(lead_id):
    import crm_research
    try:return jsonify(crm_research.save_hours(lead_id,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except LookupError as e:return jsonify(error=str(e)),404
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.get('/api/booking/connections')
def booking_connections():
    import crm_booking
    return jsonify(crm_booking.connection_status())


@app.get('/api/booking/jobs')
def booking_jobs():
    import crm_booking
    with store.connect() as con:
        crm_booking.schema(con)
        lead_id=request.args.get('lead_id',type=int)
        query="SELECT * FROM crm_booking_jobs WHERE state!='abandoned'"
        args=()
        if lead_id is not None:query+=' AND lead_id=?';args=(lead_id,)
        return jsonify(jobs=[crm_booking.public_job(dict(r),con) for r in con.execute(query+' ORDER BY updated_at DESC',args)])


@app.post('/api/leads/<int:lead_id>/book')
def book_call(lead_id):
    import crm_booking
    try:
        p = request.get_json(silent=True)
        if not isinstance(p,dict): raise ValueError('Fill in the booking details.')
        return jsonify(crm_booking.create(lead_id,p))
    except store.Conflict as e:
        return jsonify(error=str(e)),409
    except (ValueError,TypeError,AttributeError) as e:
        return jsonify(error=str(e)),400


@app.post('/api/booking/jobs/<job_id>/resume')
def resume_booking(job_id):
    import crm_booking
    try:
        p=request.get_json(silent=True) or {}
        if not isinstance(p,dict):raise ValueError('Provide the booking review details.')
        return jsonify(crm_booking.resume(job_id,reviewed_sent_mail=p.get('reviewed_sent_mail') is True))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:
        return jsonify(error=str(e)),400


@app.post('/api/booking/jobs/<job_id>/review-confirmation')
def review_booking_confirmation(job_id):
    import crm_booking
    try:return jsonify(crm_booking.review_confirmation(job_id,request.get_json(silent=True)))
    except store.Conflict as e:return jsonify(error=str(e)),409
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400


@app.post('/api/booking/jobs/<job_id>/abandon')
def abandon_booking(job_id):
    import crm_booking
    try:
        crm_booking.abandon(job_id)
        return {'ok':True}
    except ValueError as e:
        return jsonify(error=str(e)),400


def roadmap_snapshot():
    from crm_roadmap import roadmap
    from pathlib import Path
    data = roadmap()
    financials = Path(__file__).parent / 'crm_static' / 'roadmap-financials.json'
    if financials.exists():
        forecast = json.loads(financials.read_text())
        by_month = {row['month_key']: row for row in forecast['months']}
        for row in data['months']:
            row['financial'] = by_month.get(row['month_key'])
        data['financial_metadata'] = forecast['metadata']
    return data


def priorities_snapshot():
    import crm_priorities, crm_priorities_sync
    result=crm_priorities.read()
    result['notes_sync']=crm_priorities_sync.status(settings=result['settings'])
    result['roadmap']=roadmap_snapshot()
    return result


@app.get('/api/priorities')
def priorities_read():
    return jsonify(priorities_snapshot())


@app.post('/api/priorities/settings')
def priorities_settings():
    import crm_priorities
    try:
        crm_priorities.save(request.get_json(silent=True))
        return jsonify(priorities_snapshot())
    except store.Conflict as error:return jsonify(error=str(error)),409
    except (ValueError,TypeError) as error:return jsonify(error=str(error)),400


@app.post('/api/priorities/sync')
def priorities_sync():
    import crm_priorities_sync
    if not isinstance(request.get_json(silent=True),dict):
        return jsonify(error='Provide a sync request.'),400
    crm_priorities_sync.run_due(force=True)
    return jsonify(priorities_snapshot())


@app.get('/api/stats')
def stats_report():
    import crm_stats
    from datetime import datetime, timedelta
    day = datetime.now(crm_stats.LOCAL).date()
    try:
        return jsonify(crm_stats.report(request.args.get('start',(day-timedelta(days=29)).isoformat()), request.args.get('end',day.isoformat())))
    except ValueError as e:
        return jsonify(error=str(e)),400

@app.route('/api/stats/outreach', methods=['GET','POST'])
def stats_outreach():
    import crm_stats
    try:
        if request.method=='GET':
            return jsonify(crm_stats.outreach_row(request.args.get('day'),request.args.get('channel')))
        p=request.get_json(silent=True)
        if not isinstance(p,dict): raise ValueError('Check your outreach entry.')
        return jsonify(crm_stats.save_outreach(p))
    except store.Conflict as e: return jsonify(error=str(e)),409
    except ValueError as e: return jsonify(error=str(e)),400

@app.post('/api/stats/discovery')
def stats_discovery():
    import crm_stats
    try:
        p=request.get_json(silent=True)
        if not isinstance(p,dict): raise ValueError('Check your discovery entry.')
        return jsonify(crm_stats.save_discovery(p))
    except store.Conflict as e: return jsonify(error=str(e)),409
    except ValueError as e: return jsonify(error=str(e)),400

def outreach_operator():
    import hashlib
    from pathlib import Path
    expected=app.config.get('OUTREACH_WORKER_HASH')
    if expected is None:
        path=Path(__file__).with_name('crm_outreach_worker.sha256')
        expected=path.read_text().strip() if path.exists() else ''
    supplied=request.headers.get('X-BMT-Outreach-Key','')
    return bool(session.get('outreach_operator')) or bool(expected and supplied and hmac.compare_digest(hashlib.sha256(supplied.encode()).hexdigest(),expected))

@app.get('/api/email-outreach')
def email_outreach_dashboard():
    import crm_email_outreach as email
    return jsonify(email.snapshot(outreach_operator()))


@app.route('/api/email-outreach/scraped-leads', methods=['GET','POST'])
def email_research_batch():
    import crm_email_intake as research
    if not outreach_operator():
        return jsonify(error='Use the connected outreach owner browser.'),403
    try:
        if request.method=='POST':
            return jsonify(research.import_batch(request.get_json(silent=True)))
        page = request.args.get('page','1')
        if not page.isdecimal(): raise ValueError('Choose a valid page.')
        return jsonify(research.browse(request.args.get('date'), request.args.get('mode','planned'),
            int(page), request.args.get('q','')))
    except ValueError as exc:
        return jsonify(error=str(exc)),400


@app.route('/api/email-outreach/research-worker', methods=['GET','POST'])
def email_research_worker_control():
    import crm_email_intake as research
    if not outreach_operator():
        return jsonify(error='Use the connected outreach owner browser.'),403
    try:
        if request.method=='GET':
            if request.args.get('sources') in ('crm','seen'):
                after=request.args.get('after','0')
                if not after.isdecimal():raise ValueError('Invalid source page.')
                return jsonify(research.previously_researched(int(after)) if request.args['sources']=='seen' else research.source_page(int(after)))
            return jsonify(research.worker_info(request.args.get('date')))
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict):
            raise ValueError('Provide a research worker action.')
        if payload.get('action')=='pause':
            return jsonify(research.pause_worker(payload.get('paused')))
        if payload.get('action')=='import':
            return jsonify(research.import_batch(payload,nightly=True))
        if payload.get('action')=='status':
            return jsonify(research.worker_info(payload.get('planned_date'),payload))
        raise ValueError('Unknown research worker action.')
    except ValueError as exc:
        return jsonify(error=str(exc)),400


@app.get('/api/email-outreach/scraped-leads/<int:item_id>/photo')
def email_research_photo(item_id):
    import crm_email_intake as research
    if not outreach_operator():abort(403)
    content=research.photo(item_id)
    if content is None:abort(404)
    return app.response_class(content,mimetype='image/jpeg')


@app.get('/api/email-outreach/scraped-leads/<int:item_id>/preview')
def email_research_preview(item_id):
    import crm_email_intake as research
    if not outreach_operator():
        return jsonify(error='Use the connected outreach owner browser.'),403
    try:
        return jsonify(research.preview(item_id))
    except LookupError as exc:
        return jsonify(error=str(exc)),404


@app.get('/api/email-outreach/export.csv')
def email_outreach_export():
    import crm_email_outreach as email
    if not outreach_operator():
        abort(403)
    return app.response_class(email.export_csv(),mimetype='text/csv',headers={
        'Content-Disposition':'attachment; filename="bmt-email-outreach.csv"'})


@app.post('/api/email-outreach/settings')
@app.post('/api/email-outreach/drafts')
@app.post('/api/email-outreach/stage')
@app.post('/api/email-outreach/review/<reply_id>')
def email_outreach_action(reply_id=None):
    import crm_email_outreach as email
    if not outreach_operator():
        return jsonify(error='Use the connected outreach owner browser.'),403
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):
        return jsonify(error='Provide an email outreach action.'),400
    try:
        if reply_id is not None:
            email.review(reply_id,payload.get('outcome'))
        elif request.path.endswith('/settings'):
            email.set_plan(payload)
        elif request.path.endswith('/stage'):
            if payload.get('confirm') is not True:
                raise ValueError('Confirm the Instantly list import.')
            counts=email.stage_drafts()
            return jsonify(**counts,message='{pending} drafts queued for verification in Instantly.'.format(**counts))
        else:
            added=email.prepare_drafts()
            return jsonify(ok=True,message=f'{added} new drafts prepared.')
        return jsonify(ok=True)
    except LookupError as exc:
        return jsonify(error=str(exc)),404
    except ValueError as exc:
        return jsonify(error=str(exc)),400


@app.route('/api/outreach-system', methods=['GET','POST'])
def outreach_system():
    import crm_outreach_system as machine
    if request.method=='GET':return jsonify(machine.snapshot(outreach_operator()))
    if not outreach_operator():return jsonify(error='Connect this browser to the Mac worker before changing outreach controls.'),403
    p=request.get_json(silent=True)
    if not isinstance(p,dict):return jsonify(error='Provide an outreach action.'),400
    try:return jsonify(machine.action(p,owner=bool(session.get('outreach_operator'))))
    except (ValueError,TypeError) as e:return jsonify(error=str(e)),400

@app.get('/outreach-connect/<token>')
def outreach_connect(token):
    import crm_outreach_system as machine
    from flask import redirect
    if not machine.connect_operator(token):return 'This connection link expired or was already used.',403
    session['outreach_operator']=True
    session.permanent=True
    return redirect('/#system')

from trades import bp as trades_blueprint
app.register_blueprint(trades_blueprint)

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=int(os.environ.get('PORT', 5056)))
