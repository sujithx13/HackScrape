import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { LayoutDashboard, CalendarDays, Compass, ShieldCheck, RefreshCw, Search, MapPin, Globe2, Code2, Sparkles, X, ChevronRight, Menu, ExternalLink, Layers3, RotateCcw } from 'lucide-react';
import './styles.css';

async function api(path, options={}) {
  const res = await fetch('/api'+path, {...options, credentials:'same-origin', headers:{'Content-Type':'application/json',...options.headers}});
  const body = await res.json().catch(()=>({detail:'Unable to reach the server.'}));
  if(!res.ok) throw new Error(typeof body.detail==='string' ? body.detail : 'Please check the entered values.');
  return body;
}
const fmt = value => value ? new Date(value).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'}) : 'Not yet';
const day = value => value ? new Date(value+'T00:00:00').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'}) : 'Date to be confirmed';
const cx = (...values) => values.filter(Boolean).join(' ');
function Badge({value, children}){return <span className={cx('badge',value)}>{children||value}</span>}
function Empty({icon:Icon=CalendarDays,title,children}){return <div className="empty"><span className="empty-icon"><Icon size={29}/></span><h3>{title}</h3><p>{children}</p></div>}
function Button({children,icon:Icon,secondary=false,...props}){return <button className={secondary?'button secondary':'button'} {...props}>{Icon&&<Icon size={17}/>} {children}</button>}

function App(){
 const [menu,setMenu]=useState(false);
 function setMode(mode){
   setMenu(false);
   window.dispatchEvent(new CustomEvent('hs-filter',{detail:{mode}}));
 }
 return <div className={cx('app',menu&&'menu-open')}>
  <a className="skip" href="#main">Skip to content</a>
  {menu&&<button className="backdrop" onClick={()=>setMenu(false)} aria-label="Close navigation"/>}
  <aside className="sidebar">
   <a className="brand" href="/"><span className="brand-symbol"><Code2 size={25}/></span>HackScrape</a>
   <div className="nav-label">EXPLORE</div>
   <nav aria-label="Main navigation">
    <button className="nav-item active" onClick={()=>setMode('')}><Compass size={19}/>Discover Events</button>
    <button className="nav-item" onClick={()=>setMode('Online')}><Globe2 size={19}/>Online Events</button>
    <div className="sidebar-note"><MapPin size={19}/><div><strong>Event coverage</strong><p>Tamil Nadu and online</p></div></div>
   </nav>
  </aside>
  <div className="main-wrap">
   <header className="topbar"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={()=>setMenu(true)}><Menu/></button><span className="breadcrumb">Explore<ChevronRight size={13}/>Discover events</span></header>
   <main id="main"><Guest/></main>
   <footer>HackScrape <span>•</span> Events sourced from <a href="https://www.knowafest.com" target="_blank" rel="noreferrer">Knowafest</a></footer>
  </div>
 </div>
}

function Guest(){
 const [defaultCity,setDefaultCity]=useState('Coimbatore');
 const [result,setResult]=useState(null),[filters,setFilters]=useState({q:'',city:'Coimbatore',category:'',mode:'',sort:'soonest',when:'',free:false}),[busy,setBusy]=useState(true),[error,setError]=useState(''),[selected,setSelected]=useState(null),[layout,setLayout]=useState('grid');
 const update=(key,value)=>setFilters(f=>({...f,[key]:value}));
 useEffect(()=>{api('/preferences').then(p=>{setDefaultCity(p.default_city);setFilters(f=>({...f,city:p.default_city}))}).catch(()=>{})},[]);
 useEffect(()=>{const f=e=>setFilters(s=>({...s,...e.detail}));window.addEventListener('hs-filter',f);return()=>window.removeEventListener('hs-filter',f)},[]);
 useEffect(()=>{let alive=true;const controller=new AbortController();setBusy(true);const timeout=setTimeout(()=>{const params=new URLSearchParams(Object.entries(filters).map(([k,v])=>[k,String(v)]));api('/events?'+params,{signal:controller.signal}).then(data=>{if(alive){setResult(data);setError('')}}).catch(e=>{if(alive&&e.name!=='AbortError')setError(e.message)}).finally(()=>{if(alive)setBusy(false)})},200);return()=>{alive=false;clearTimeout(timeout);controller.abort()}},[filters]);
 const events=result?.events||[];
 const cities=[...new Set([defaultCity,'Coimbatore','Chennai','Madurai','Tiruchirappalli','Salem','Erode','Vellore',...(result?.cities||[])])].sort();
 return <><div className="page-heading"><div><span className="eyebrow">YOUR NEXT CHAPTER STARTS HERE</span><h1>Discover Events</h1></div><span className="refresh-note"><RefreshCw size={14}/>Updated daily</span></div>
 <section className="hero guest-hero"><div><span className="eyebrow">A LITTLE CURIOSITY. A LOT OF POSSIBILITY.</span><h2>Find your people.<br/>Build your next big thing.</h2><p>Hackathons, coding challenges and technical workshops.<br className="desktop"/> In Tamil Nadu, and wherever you connect online.</p><div className="hero-chips"><span><MapPin size={14}/>Tamil Nadu</span><span><Globe2 size={14}/>Online, anywhere</span></div></div><div className="hero-art" aria-hidden="true"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><div className="code-tile"><Code2 size={50}/></div><span className="floating-spark"><Sparkles size={24}/></span><span className="floating-braces">{'{ }'}</span></div></section>
 <section className="discovery"><div className="section-heading"><div><h2>Find what moves you.</h2><p>Your city. Your interests. Your next opportunity.</p></div><span className="source-label">CURATED FOR STUDENTS</span></div>
 <div className="filter-panel"><div className="filter-top"><div className="search-box"><Search size={19}/><input aria-label="Search events" placeholder="Search an event, topic or college…" value={filters.q} onChange={e=>update('q',e.target.value)}/></div><label className="city-picker"><MapPin size={18}/><select aria-label="City" value={filters.city} onChange={e=>update('city',e.target.value)}><option value="">All Tamil Nadu</option>{cities.map(c=><option key={c}>{c}</option>)}</select></label></div>
 <div className="filter-bottom"><label>Event type<select value={filters.category} onChange={e=>update('category',e.target.value)}><option value="">All technical events</option>{['Hackathons','Technical Events','Workshops','Symposiums','Project Exhibitions','Training Programs','Conferences','Seminars','Webinar'].map(c=><option key={c}>{c}</option>)}</select></label><label>Mode<select value={filters.mode} onChange={e=>update('mode',e.target.value)}><option value="">Any mode</option><option>Offline</option><option>Online</option><option>Hybrid</option></select></label><label>When<select value={filters.when} onChange={e=>update('when',e.target.value)}><option value="">Any upcoming date</option><option value="week">Next 7 days</option><option value="month">Next 30 days</option></select></label><label className="check-label"><input type="checkbox" checked={filters.free} onChange={e=>update('free',e.target.checked)}/>Free events only</label><button className="text-button reset" onClick={()=>setFilters({q:'',city:defaultCity,category:'',mode:'',sort:'soonest',when:'',free:false})}><RotateCcw size={14}/>Reset</button></div></div>
 <div className="results-toolbar"><div><h3>{busy?'Finding events…':`${result?.total||0} events to explore`}</h3><p>{filters.city||'Tamil Nadu'} + online events {result?.last_sync&&<span> · Last checked {fmt(result.last_sync)}</span>}</p></div><div className="sort"><label>Sort by<select value={filters.sort} onChange={e=>update('sort',e.target.value)}><option value="soonest">Soonest first</option><option value="newest">Recently added</option><option value="name">Event name</option></select></label><button className={cx('icon-button',layout==='grid'&&'selected')} aria-label="Grid view" onClick={()=>setLayout('grid')}><LayoutDashboard size={18}/></button><button className={cx('icon-button',layout==='list'&&'selected')} aria-label="List view" onClick={()=>setLayout('list')}><Menu size={18}/></button></div></div>
 {error?<div className="notice error" role="alert">{error}</div>:busy&&!result?<div className="skeleton-grid">{[1,2,3].map(i=><div key={i} className="skeleton"/>)}</div>:events.length?<div className={cx('event-grid',layout==='list'&&'list-layout')}>{events.map(event=><EventCard key={event.id} event={event} onSelect={()=>setSelected(event)}/>)}</div>:<Empty icon={Compass} title="Your next opportunity is on its way.">There are no published events matching these filters yet. Try all Tamil Nadu or a different event type.</Empty>}
 </section><div className="attribution"><ShieldCheck size={20}/><div><strong>Better discovery starts with clear information.</strong><p>Always check the original event page for eligibility, deadlines and the latest organizer updates.</p></div></div>
 {selected&&<EventDialog event={selected} close={()=>setSelected(null)}/>}
 </>
}

function EventCard({event,onSelect}){
 const isHack=/hack.?athon|hackz|protothon|coding/i.test(event.category+' '+event.title+' '+event.description);
 return <article className="event-card"><div className={cx('event-art',isHack?'art-hack':event.mode==='Online'?'art-online':'art-workshop',event.cover_image&&'with-cover')}>{event.cover_image&&<img className="event-cover" src={event.cover_image} alt={event.title+' cover'} loading="lazy" onError={e=>{e.currentTarget.hidden=true}}/>}<span className="art-symbol" aria-hidden="true">{isHack?<Code2 size={55}/>:event.mode==='Online'?<Globe2 size={53}/>:<Layers3 size={53}/>}</span><span className="art-caption">{(event.category||'TECH EVENT').toUpperCase()}</span><Badge value="mode">{event.mode||'Event'}</Badge></div><div className="event-content"><span className="event-type">{event.category}</span><button className="event-title" onClick={onSelect}>{event.title}</button><p className="organizer">{event.organizer}</p><div className="event-meta"><span><CalendarDays size={15}/>{day(event.start_date)}</span><span><MapPin size={15}/>{event.mode==='Online'?'Online':event.city}</span></div><div className="event-footer"><strong>{event.price||'See event for fees'}</strong><Button secondary onClick={onSelect}>View Details</Button></div></div></article>
}

function EventDialog({event,close}){
 const ref=useRef();useEffect(()=>{const el=ref.current;el.showModal();const onCancel=e=>{e.preventDefault();close()};el.addEventListener('cancel',onCancel);return()=>{el.removeEventListener('cancel',onCancel);el.close()}},[]);
 return <dialog className="event-dialog" ref={ref} onClick={e=>{if(e.target===e.currentTarget)close()}}><div className="dialog-head"><span className="eyebrow">{event.category||'EVENT DETAILS'}</span><button className="icon-button" aria-label="Close event details" onClick={close}><X/></button></div><h2>{event.title}</h2>{event.cover_image&&<img className="dialog-cover" src={event.cover_image} alt={event.title+' cover'}/>}<p className="organizer">{event.organizer}</p><div className="detail-facts"><span><CalendarDays/>{day(event.start_date)}{event.end_date&&event.end_date!==event.start_date?' – '+day(event.end_date):''}</span><span><MapPin/>{[event.city,event.state].filter(Boolean).join(', ')||'Location to be confirmed'}</span><span><Globe2/>{event.mode||'See source for mode'}</span><span><Layers3/>{event.price||'See source for fees'}</span></div><h3>About the event</h3><p className="description">{event.description||'Full details have not been collected yet. Visit the original listing for the latest information.'}</p><div className="dialog-actions"><a className="button" href={event.source_url} target="_blank" rel="noreferrer"><ExternalLink size={16}/>Original Listing</a>{event.registration_url&&<a className="button secondary" href={event.registration_url} target="_blank" rel="noreferrer">Organizer Website</a>}</div><p className="fine-print">Registration status and deadlines can change. Confirm on the original listing.</p></dialog>
}

createRoot(document.getElementById('root')).render(<App/>);
