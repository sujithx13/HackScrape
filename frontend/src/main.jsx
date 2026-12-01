import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './styles.css';

function App() {
  const [events, setEvents] = useState(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [city, setCity] = useState('Coimbatore');
  const [category, setCategory] = useState('');
  const [mode, setMode] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/events', { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error('Could not load events.');
        return response.json();
      })
      .then(setEvents)
      .catch(error => {
        if (error.name !== 'AbortError') setError('Could not load events.');
      });
    return () => controller.abort();
  }, []);

  const allEvents = events ?? [];
  const cities = [...new Set(allEvents.map(event => event.city).filter(Boolean))].sort();
  const categories = [...new Set(allEvents.map(event => event.category))].sort();
  const search = query.trim().toLowerCase();
  const visibleEvents = allEvents.filter(event =>
    (!city || event.city === city || event.mode === 'Online') &&
    (!category || event.category === category) &&
    (!mode || event.mode === mode) &&
    [event.title, event.category, event.city].some(value => value.toLowerCase().includes(search))
  );

  return (
    <>
      <header><a href="/">HackScrape</a></header>
      <main>
        <h1>Discover events</h1>
        <p>Sample listings for Tamil Nadu and online.</p>
        <div className="filters">
          <label>Search<input value={query} onChange={e => setQuery(e.target.value)} /></label>
          <label>City
            <select value={city} onChange={e => setCity(e.target.value)}>
              <option value="">All cities</option>
              {cities.map(value => <option key={value}>{value}</option>)}
            </select>
          </label>
          <label>Event type
            <select value={category} onChange={e => setCategory(e.target.value)}>
              <option value="">All types</option>
              {categories.map(value => <option key={value}>{value}</option>)}
            </select>
          </label>
          <label>Mode
            <select value={mode} onChange={e => setMode(e.target.value)}>
              <option value="">Any mode</option>
              <option>In person</option>
              <option>Online</option>
            </select>
          </label>
        </div>
        {error ? <p role="alert">{error}</p> : !events ? <p>Loading events…</p> : (
          <section aria-label="Event listings">
            <p>{visibleEvents.length ? `${visibleEvents.length} events` : 'No matching events.'}</p>
            <div className="events">
              {visibleEvents.map(event => (
                <article key={event.id}>
                  <span className="category">{event.category}</span>
                  <h2>{event.title}</h2>
                  <p>{event.city ? `${event.city} · ${event.mode}` : event.mode}</p>
                </article>
              ))}
            </div>
          </section>
        )}
      </main>
    </>
  );
}

createRoot(document.getElementById('root')).render(<App />);
