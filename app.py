import os,sqlite3,secrets,time,calendar,re,getpass,sys
from datetime import datetime
from zoneinfo import ZoneInfo
from flask import *
from editorial import feature_stories, get_stories
from werkzeug.security import generate_password_hash,check_password_hash
app=Flask(__name__)
os.umask(0o077)
app.config.update(SECRET_KEY=secrets.token_hex(32),SESSION_COOKIE_SECURE=os.getenv('HTTPS')=='1',SESSION_COOKIE_SAMESITE='Lax',MAX_CONTENT_LENGTH=32768,PERMANENT_SESSION_LIFETIME=28800)
sports=['Foot','Tennis','Basket','Hockey']
cats=['Branche montante','Paris fun','Paris safe','Paris ultra safe']
slugs=['montante','fun','safe','ultra-safe']
zone=ZoneInfo('Europe/Paris')
def db():
 if 'db' not in g:
  g.db=sqlite3.connect(os.getenv('DATABASE','rms.db'))
  g.db.row_factory=sqlite3.Row
 return g.db
@app.teardown_appcontext
def close(e):
 if 'db' in g:g.db.close()
def q(sql,*args):return db().execute(sql,args)
with app.app_context():
 db().executescript('''create table if not exists users(id integer primary key,email text unique,pw text,admin integer,end integer default 0,plan integer default 0);
 create table if not exists public_posts(post integer primary key);
 create table if not exists tracked(uid integer,post integer,stake integer,price integer,title text,selection text,kick text,personal text,primary key(uid,post));
 create table if not exists balances(uid integer primary key,initial integer,balance integer);
 create table if not exists daily(day text primary key,post integer unique);
 create table if not exists posts(id integer primary key,sport integer,cat integer,title text,kick text,body text,author integer,result text default 'En attente');
 create table if not exists attempts(ip text,t integer);''')
 columns={r[1] for r in q('pragma table_info(posts)')}
 for field in ["rate integer","draft integer default 0","selection text default ''","odds text default ''","league text default ''","star integer default 0","version integer default 0"]:
  if field.split()[0] not in columns:q('alter table posts add column '+field)
 db().commit()
def fmt(t):return datetime.fromtimestamp(t,zone).strftime('%d/%m/%Y à %Hh%M')
def ledger(uid):
 rows=q("""select t.*,coalesce(t.personal,p.result) as status from tracked t
 join posts p on p.id=t.post where t.uid=? order by t.rowid desc""",uid)
 bets={}
 wins=losses=pending=profit=refunds=0
 for row in rows:
  item=dict(row)
  status=item['status']
  stake=item['stake']
  change=0
  if status=='Gagné':
   wins+=1
   change=(stake*(item['price']-100)+50)//100
  elif status=='Perdu':
   losses+=1
   change=-stake
  elif status=='En attente':pending+=stake
  else:refunds+=1
  item['change']=change
  profit+=change
  bets[item['post']]=item
 total=wins+losses
 return dict(bets=bets,wins=wins,losses=losses,pending=pending,profit=profit,refunds=refunds,
             rate=round(100*wins/total,1) if total else None,offset=profit-pending)

@app.post('/suivi/<int:pid>')
def follow(pid):
 if not g.active:abort(403)
 uid=g.user['id']
 f=request.form
 db().execute('begin immediate')
 bank=q('select balance from balances where uid=?',uid).fetchone()
 if not bank:return redirect('/compte#bankroll')
 data=ledger(uid)
 old=data['bets'].get(pid)
 if f.get('action')=='remove':
  q('delete from tracked where uid=? and post=?',uid,pid)
  flash('Suivi supprimé et solde recalculé.')
 elif f.get('action')=='status':
  if not old:abort(404)
  status=f.get('status','')
  if status not in ('','Gagné','Perdu','Annulé','En attente'):abort(400)
  q('update tracked set personal=? where uid=? and post=?',status or None,uid,pid)
  flash('Résultat personnel enregistré.' if status else 'Suivi automatique réactivé.')
 else:
  p=q('select * from posts where id=? and draft=0',(pid)).fetchone()
  if not p:abort(404)
  if old:return redirect('/compte#suivi')
  if p['result']!='En attente':
   flash('Ce pronostic est déjà clôturé.')
   return redirect('/compte')
  try:
   stake=units(f.get('stake',''),999999999)
   price=units(f.get('price',''),999999)
   if not stake or price<100:raise ValueError
  except ValueError:
   flash('Vérifie la mise et la cote décimale (minimum 1,00).')
   return redirect('/pronostics')
  if stake>bank['balance']+data['offset']:
   flash('Cette mise dépasse ton solde disponible.')
   return redirect('/compte')
  q('insert into tracked(uid,post,stake,price,title,selection,kick) values(?,?,?,?,?,?,?)',uid,pid,stake,price,p['title'],p['selection'],p['kick'])
  flash('Pari enregistré. La mise est réservée.')
 db().commit()
 return redirect('/compte#suivi')

@app.before_request
def before():
 g.user=q('select * from users where id=?',session.get('uid')).fetchone()
 g.admin=bool(g.user and g.user['admin'])
 g.active=g.admin or bool(g.user and g.user['end']>time.time())
 g.bank=q('select initial,balance from balances where uid=?',g.user['id']).fetchone() if g.active else None
 if g.bank:
  g.stats=ledger(g.user['id'])
  g.bank=dict(g.bank)
  g.bank['balance']+=g.stats['offset']
 if request.method=='POST' and (not session.get('token') or request.form.get('token')!=session['token']):abort(403)
 session.setdefault('token',secrets.token_hex(24))
@app.after_request
def headers(r):
 r.headers.update({'Cache-Control':'private, no-store','Content-Security-Policy':"default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'",'X-Content-Type-Options':'nosniff','Referrer-Policy':'same-origin','X-Frame-Options':'DENY'})
 if app.config['SESSION_COOKIE_SECURE']:r.headers['Strict-Transport-Security']='max-age=31536000'
 return r
def page(title,**kw):return render_template('page.html',title=title,sports=sports,cats=cats,slugs=slugs,fmt=fmt,**kw)
@app.get('/')
def home():
 now=datetime.now(zone)
 pick=q("select id,kick,sport from daily join posts on posts.id=daily.post where day=? and draft=0 and result='En attente'",now.date().isoformat()).fetchone()
 kick=datetime.fromisoformat(pick['kick']).replace(tzinfo=zone).timestamp() if pick else 0
 free=q('select posts.* from posts join public_posts on posts.id=public_posts.post where draft=0 order by kick desc,id desc').fetchall()
 cutoff=now.strftime('%Y-%m-%dT%H:%M')
 settled="draft=0 and result in ('Gagné','Perdu','Annulé') and kick<>'' and kick<=?"
 counts=[[0,0,0] for _ in range(5)]
 for group in q('select cat,result,count(*) from posts where '+settled+' group by cat,result',cutoff):
  idx=['Gagné','Perdu','Annulé'].index(group[1])
  counts[0][idx]+=group[2]
  counts[group[0]+1][idx]+=group[2]
 finished=q('select title,sport,cat,kick,result from posts where '+settled+' and kick>=? order by kick desc,id desc',cutoff,now.date().isoformat()+'T00:00').fetchall()
 return page('Accueil',counts=counts,finished=finished,day=now.strftime('%d/%m/%Y'),free=free,editorial=feature_stories(now.date()),public_ids={p['id'] for p in free},pick=pick,kick=int(kick*1000),now=int(now.timestamp()*1000))
@app.get('/actualites')
def news():
 sport=request.args.get('sport')
 if sport and sport not in sports:abort(404)
 return page('Actualités',news_sport=sport,editorial=get_stories(datetime.now(zone).date(),sport))
@app.get('/rubriques')
def rub():return page('Rubriques')
@app.route('/abonnements',methods=['GET','POST'])
def plans():
 if request.method=='POST':
  if not g.user:return redirect('/inscription')
  if request.form['plan'] not in ['1','3'] or g.admin:abort(400)
  q('update users set plan=? where id=?',request.form['plan'],g.user['id'])
  db().commit()
  return redirect('/compte')
 return page('Abonnements')
@app.route('/connexion',methods=['GET','POST'])
@app.route('/inscription',methods=['GET','POST'])
def auth():
 reg=request.path=='/inscription'
 if request.method=='POST':
  now=int(time.time())
  q('delete from attempts where t<?',now-600)
  if q('select count(*) from attempts where ip=?',request.remote_addr).fetchone()[0]>=15:abort(429)
  q('insert into attempts values(?,?)',request.remote_addr,now)
  db().commit()
  email=request.form['email'].strip().lower()
  pw=request.form['pw']
  if reg and re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email) and len(email)<=254 and 12<=len(pw)<=256 and request.form.get('adult'):
   try:
    q('insert into users(email,pw,admin) values(?,?,0)',email,generate_password_hash(pw))
    db().commit()
   except sqlite3.IntegrityError:
    flash('Inscription impossible. Essayez de vous connecter.')
    return redirect(request.path)
  elif reg:abort(400)
  u=q('select * from users where email=?',email).fetchone()
  if u and check_password_hash(u['pw'],pw):
   session.clear()
   session.permanent=True
   session['uid']=u['id']
   return redirect('/admin' if u['admin'] else '/compte')
  flash('Identifiants incorrects.')
 return page('Inscription' if reg else 'Connexion')
@app.route('/compte',methods=['GET','POST'])
def account():
 if request.method=='POST':
  session.clear()
  return redirect('/')
 if not g.user:return redirect('/connexion')
 return page('Mon compte')
@app.get('/pronostics')
@app.get('/pronostics/<slug>')
def posts(slug=None):
 if slug and slug not in slugs:abort(404)
 if not g.active:
  flash('Un abonnement actif est nécessaire pour lire les pronostics.')
  return redirect('/abonnements')
 sport=request.args.get('sport')
 rows=[p for p in q('select * from posts where draft=0 order by kick desc') if (not slug or p['cat']==slugs.index(slug)) and (not sport or sports[p['sport']]==sport)]
 return page(cats[slugs.index(slug)] if slug else 'Pronostics',rows=rows,featured={r[0] for r in q('select post from daily')},public_ids={r[0] for r in q('select post from public_posts')})
@app.route('/admin',methods=['GET','POST'])
def admin():
 if not g.admin:abort(403)
 if request.method=='POST':
  f=request.form
  if 'member' in f:
   db().execute('begin immediate')
   u=q('select * from users where id=? and admin=0',f['member']).fetchone()
   if not u or f['months'] not in ['0','1','3']:abort(400)
   n=int(f['months'])
   d=datetime.fromtimestamp(max(time.time(),u['end']),zone)
   y,m=divmod(d.month-1+n,12)
   end=d.replace(year=d.year+y,month=m+1,day=min(d.day,calendar.monthrange(d.year+y,m+1)[1])).timestamp()
   q('update users set end=?,plan=0 where id=?',int(end) if n else 0,u['id'])
   flash('Accès mis à jour.')
   db().commit()
   return redirect('/admin?view=members')
  db().execute('begin immediate')
  pid=f.get('edit') or f.get('post')
  if pid:
   old=q('select * from posts where id=?',pid).fetchone()
   if not old:abort(404)
   if str(old['version'])!=f.get('version'):
    flash('Ce pronostic a changé entre-temps. Vérifiez la dernière version avant de modifier.')
    return redirect('/admin?edit='+str(old['id']))
   pid=old['id']
  if 'result' in f:
   if not pid or old['draft'] or f['result'] not in ['Gagné','Perdu','Annulé','En attente']:abort(400)
   q('update posts set result=?,version=version+1 where id=?',f['result'],pid)
   flash('Résultat enregistré.')
  else:
   draft=int(f.get('action')=='draft')
   if f['sport'] not in sports or f['cat'] not in cats or not f['title'].strip() or (not draft and not f['body'].strip()):abort(400)
   kick=f['kick']
   if kick or not draft:
    try:
     d=datetime.strptime(kick,'%Y-%m-%dT%H:%M')
     if datetime.fromtimestamp(d.replace(tzinfo=zone).timestamp(),zone).replace(tzinfo=None)!=d:raise ValueError
    except ValueError:abort(400)
   odds=f.get('odds','').strip().replace(',','.')
   if odds and (not re.fullmatch(r'[0-9]{1,4}([.][0-9]{1,2})?',odds) or float(odds)<1):abort(400)
   try:rate=units(f['rate'],10000) if f.get('rate','').strip() else None
   except ValueError:abort(400)
   args=(sports.index(f['sport']),cats.index(f['cat']),f['title'].strip(),kick,f['body'].strip(),g.user['id'],draft,f.get('selection','').strip(),odds,f.get('league','').strip(),int(bool(f.get('daily'))),rate)
   if pid:
    q('update posts set sport=?,cat=?,title=?,kick=?,body=?,author=?,draft=?,selection=?,odds=?,league=?,star=?,rate=?,version=version+1 where id=?',*args,pid)
   else:
    pid=q('insert into posts(sport,cat,title,kick,body,author,draft,selection,odds,league,star,rate) values(?,?,?,?,?,?,?,?,?,?,?,?)',*args).lastrowid
   if f.get('public'):q('insert or ignore into public_posts values(?)',pid)
   else:q('delete from public_posts where post=?',pid)
   q('delete from daily where post=?',pid)
   if f.get('daily') and not draft:
    day=d.date().isoformat()
    q('update posts set star=0,version=version+1 where id in (select post from daily where day=?)',day)
    q('insert or replace into daily values(?,?)',day,pid)
   flash('Brouillon enregistré.' if draft else 'Prono publié sur l’accueil.' if f.get('public') else 'Prono publié dans l’espace VIP.')
  db().commit()
  return redirect('/admin?view=posts')
 edit=q('select * from posts where id=?',request.args.get('edit')).fetchone()
 view='write' if edit else request.args.get('view','dashboard')
 cat=request.args.get('cat',0,type=int)
 if cat not in range(4):cat=0
 members=q('select * from users where admin=0 order by plan desc,email').fetchall()
 rows=q('select posts.*,users.email as editor from posts left join users on posts.author=users.id order by posts.id desc').fetchall()
 return page('Administration',public_ids={r[0] for r in q('select post from public_posts')},featured={r[0] for r in q('select post from daily')},members=members,rows=rows,edit=edit,view=view,cat=cat,clock=time.time(),pending=sum(bool(u['plan']) for u in members),drafts=sum(p['draft'] for p in rows))
def units(raw,limit):
 raw=raw.strip().replace(',','.')
 if not re.fullmatch(r'[0-9]{1,7}([.][0-9]{1,2})?',raw):raise ValueError
 a,_,b=raw.partition('.')
 value=int(a)*100+int(b.ljust(2,'0'))
 if value>limit:raise ValueError
 return value

@app.template_filter('amount')
def amount(value):
 if value is not None and value<0:return '−'+amount(-value)
 return f'{value//100},{value%100:02d}' if value is not None else ''

@app.template_filter('percent')
def percent(value):return amount(value).rstrip('0').rstrip(',')

@app.route('/bankroll',methods=['GET','POST'])
def bankroll():
 if not g.user:return redirect('/connexion')
 if not g.active:return redirect('/abonnements')
 if request.method=='POST':
  db().execute('begin immediate')
  if request.form.get('remove'):
   q('delete from tracked where uid=?',g.user['id'])
   q('delete from balances where uid=?',g.user['id'])
   flash('Bankroll supprimée.')
  else:
   try:balance=units(request.form.get('balance',''),999999999)
   except ValueError:
    flash('Saisissez un montant positif ou nul avec deux décimales au maximum.')
    return redirect('/compte#bankroll')
   q('insert into balances(uid,initial,balance) values(?,?,?) on conflict(uid) do update set balance=excluded.balance',g.user['id'],balance,balance-ledger(g.user['id'])['offset'])
   flash('Bankroll enregistrée.')
  db().commit()
  return redirect('/compte#bankroll')
 return redirect('/compte#bankroll')

@app.get('/robots.txt')
def robots():return Response('User-agent: *\nDisallow: /admin\nDisallow: /compte\nDisallow: /pronostics',mimetype='text/plain')
if __name__=='__main__':
 if 'admin' in sys.argv:
  with app.app_context():
   email=input('Adresse e-mail : ').strip().lower()
   pw=getpass.getpass('Mot de passe : ')
   if '@' not in email or not 12<=len(pw)<=256:sys.exit('Adresse ou mot de passe invalide')
   q('insert into users(email,pw,admin) values(?,?,1)',email,generate_password_hash(pw))
   db().commit()
 else:
  from waitress import serve
  serve(app,host='0.0.0.0',port=int(os.getenv('PORT','3000')))
