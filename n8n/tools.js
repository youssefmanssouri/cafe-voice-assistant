// Business tools used by the n8n workflow. build_workflow.py copies the shared part
// and one tool at a time into each Code Tool node. MENU comes from data/menu.json.

//--- shared
const norm = (s) => String(s || '').toLowerCase().normalize('NFD').replace(/[^a-z ]/g, '').trim().replace(/s$/, '');
const findItem = (name) => {
  const n = norm(name);
  if (!n) return undefined;
  return MENU.items.find((i) => norm(i.name) === n)
    || MENU.items.find((i) => norm(i.name).includes(n) || n.includes(norm(i.name)));
};
const money = (x) => Math.round(x * 100) / 100;

//--- clock
// Every date and time is the café's local time.
const paris = (d = new Date()) => {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(d).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, minutes: Number(p.hour) * 60 + Number(p.minute) };
};
const noon = (date) => new Date(`${date}T12:00:00Z`);
const addDays = (date, n) => new Date(noon(date).getTime() + n * 86400000).toISOString().slice(0, 10);
const hours = (date) => ([0, 6].includes(noon(date).getUTCDay()) ? [540, 1020] : [450, 1140]);
const clock = (m) => `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`;
const spoken = (date) => new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', weekday: 'long', day: 'numeric', month: 'long' }).format(noon(date)).replace(',', '');

//--- store
// n8n keeps this object between runs of the published workflow (not in editor tests).
const store = $getWorkflowStaticData('global');
const session = String($('Webhook').first().json.body.sessionId || '');
const run = String($execution.id);
const remember = (kind, value) => {
  const all = { ...(store[kind] || {}) };
  delete all[session];
  if (value) all[session] = { run, ...value };
  // Only the last 50 conversations are kept.
  store[kind] = Object.fromEntries(Object.entries(all).slice(-50));
};
const pending = (kind) => (store[kind] || {})[session];
const add = (kind, value) => {
  const number = (store[`${kind}_last`] || 100) + 1;
  store[`${kind}_last`] = number;
  store[kind] = [...(store[kind] || []), { number, ...value }].slice(-300);
  return number;
};

//--- list_menu
const wanted = norm(query.category);
const items = MENU.items.filter((i) => !wanted || wanted === 'all' || norm(i.category) === wanted);
if (!items.length) return JSON.stringify({ error: 'unknown category', categories: [...new Set(MENU.items.map((i) => i.category))] });
return JSON.stringify({
  category: query.category || 'all',
  products: items.filter((i) => i.stock > 0).map((i) => `${i.name} ${i.price.toFixed(2)} euros`).join(', '),
  sold_out: items.filter((i) => i.stock === 0).map((i) => i.name).join(', ') || 'none',
});

//--- check_product
const item = findItem(query.name);
if (!item) return JSON.stringify({ error: `"${query.name}" is not on the menu` });
return JSON.stringify({
  name: item.name, price_eur: item.price, available: item.stock > 0, allergens: item.allergens,
  // The app reads this sentence aloud as it is, so the LLM cannot change it.
  allergen_answer: (item.allergens.length
    ? `The ${item.name} contains ${item.allergens.join(', ')}.`
    : `The ${item.name} has no listed allergens.`) + ' All our food is made in a shared kitchen, so traces are possible.',
});

//--- find_products_without
const known = [...new Set(MENU.items.flatMap((i) => i.allergens))];
const same = { dairy: 'milk', lactose: 'milk', wheat: 'gluten' };
const asked = [].concat(query.allergens || []).map((a) => same[norm(a)] || norm(a));
const allergens = known.filter((a) => asked.includes(norm(a)));
// An allergen that is not in our data must never produce a list that looks safe.
if (!asked.length || allergens.length !== new Set(asked).size) {
  return JSON.stringify({ error: 'unknown allergen', known_allergens: known,
    allergen_answer: 'I don\'t have reliable information about that allergen. Please ask a staff member.' });
}
const found = MENU.items.filter((i) => i.stock > 0 && !i.allergens.some((a) => allergens.includes(a))).map((i) => i.name);
return JSON.stringify({
  without: allergens, products: found,
  allergen_answer: (found.length
    ? `These products have no ${allergens.join(' or ')} as an ingredient: ${found.join(', ')}.`
    : `Every product we have today contains ${allergens.join(' or ')}.`) + ' All our food is made in a shared kitchen, so traces are possible.',
});

//--- quote_order
const lines = [];
const problems = [];
// The same product listed twice becomes one line.
const merged = new Map();
for (const wanted of query.items || []) {
  const key = findItem(wanted.name)?.name || wanted.name;
  merged.set(key, (merged.get(key) || 0) + Number(wanted.quantity));
}
for (const [name, quantity] of merged) {
  const item = findItem(name);
  if (!item) problems.push(`${name} is not on the menu`);
  else if (!Number.isInteger(quantity) || quantity < 1) problems.push(`invalid quantity for ${item.name}`);
  else if (quantity > item.stock) problems.push(item.stock ? `only ${item.stock} ${item.name} left` : `${item.name} is sold out today`);
  else lines.push({ name: item.name, quantity, line_total: money(item.price * quantity), allergens: item.allergens });
}
if (problems.length || !lines.length) return JSON.stringify({ error: problems.join('; ') || 'no items given' });
const subtotal = money(lines.reduce((sum, l) => sum + l.line_total, 0));
// The discount comes only from the subtotal. The LLM has no way to pass its own discount.
const rule = [...MENU.discounts].sort((a, b) => b.min_subtotal - a.min_subtotal).find((d) => subtotal >= d.min_subtotal);
const percent = rule ? rule.percent : 0;
const total = money(subtotal * (1 - percent / 100));
// place_order can only order what was priced here.
if (typeof remember === 'function') {
  // The same order priced again keeps its first message number, so one yes is enough.
  const key = (l) => l.map((x) => `${x.quantity} ${x.name}`).sort().join();
  const old = pending('quotes');
  remember('quotes', { lines, total, ...(old && key(old.lines) === key(lines) ? { run: old.run } : {}) });
}
return JSON.stringify({
  lines, subtotal_eur: subtotal, discount_percent: percent, total_eur: total,
  // Read aloud as it is, so the customer hears the quantities that were really used.
  quote_answer: `That is ${lines.map((l) => `${l.quantity} ${l.name}`).join(', ')}. `
    + (percent ? `With ${percent} percent group discount, the` : 'The') + ` total is ${total.toFixed(2)} euros.`,
});

//--- check_opening_hours
const now = new Date();
const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Europe/Paris', weekday: 'long', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
}).formatToParts(now).map((p) => [p.type, p.value]));
const weekend = ['Saturday', 'Sunday'].includes(parts.weekday);
const [open, close] = weekend ? ['09:00', '17:00'] : ['07:30', '19:00'];
const time = `${parts.hour}:${parts.minute}`;
return JSON.stringify({ day: parts.weekday, time, opens: open, closes: close, open_now: time >= open && time < close });

//--- open_ticket
return JSON.stringify({
  ticket_id: 'LUNA-' + Math.random().toString(36).slice(2, 7).toUpperCase(),
  reason: String(query.reason || 'other'), summary: String(query.summary || ''),
  status: 'waiting for a manager',
});

//--- place_order
// The LLM cannot choose items or prices here: the order is the last quote of this conversation.
const quote = pending('quotes');
if (!quote) return JSON.stringify({ error: 'no quote', answer: 'I need to price your order first. What would you like to order?' });
const list = quote.lines.map((l) => `${l.quantity} ${l.name}`).join(', ');
if (quote.run === run) {
  return JSON.stringify({ needs_confirmation: true,
    answer: `That is ${list}. The total is ${quote.total.toFixed(2)} euros. Shall I place this order?` });
}
const count = quote.lines.reduce((sum, l) => sum + l.quantity, 0);
const prep = count > 10 ? 40 : 15;
const now = paris();
const [open, close] = hours(now.date);
let wait = prep;
let when = `in about ${prep} minutes`;
if (now.minutes < open || now.minutes + prep > close) {
  const day = now.minutes < open ? now.date : addDays(now.date, 1);
  const start = hours(day)[0] + prep;
  wait = (day === now.date ? 0 : 1440) + start - now.minutes;
  when = `${day === now.date ? 'today' : 'tomorrow'} at ${clock(start)}, because we are closed now`;
}
const number = add('orders', { lines: quote.lines, total: quote.total, ready_at: Date.now() + wait * 60000 });
remember('quotes', null);
return JSON.stringify({ order_number: number, lines: quote.lines, total_eur: quote.total,
  answer: `Your order is placed. Your order number is ${number}: ${list}, for ${quote.total.toFixed(2)} euros. It will be ready ${when}. You pay at the counter.` });

//--- order_status
const order = (store.orders || []).find((o) => o.number === Number(query.order_number));
if (!order) return JSON.stringify({ error: 'not found', answer: `I can't find order ${Number(query.order_number) || 'with that number'}. Please check the number.` });
// The status is estimated from the preparation time. The staff do not update it.
const left = Math.ceil((order.ready_at - Date.now()) / 60000);
const until = left > 90 ? `about ${Math.round(left / 60)} hours` : `about ${left} minute${left === 1 ? '' : 's'}`;
return JSON.stringify({ order_number: order.number, ready: left <= 0,
  answer: left <= 0 ? `Order ${order.number} should be ready at the counter.` : `Order ${order.number} is not ready yet. It should be ready in ${until}.` });

//--- book_table
const DAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
const now = paris();
const readDay = (text) => {
  const t = String(text || '').toLowerCase();
  const iso = t.match(/\d{4}-\d{2}-\d{2}/);
  if (iso) return Number.isNaN(noon(iso[0]).getTime()) ? '' : iso[0];
  if (t.includes('tomorrow')) return addDays(now.date, 1);
  if (/today|tonight|this (morning|afternoon|evening)/.test(t)) return now.date;
  const wanted = DAYS.findIndex((d) => t.includes(d));
  return wanted < 0 ? '' : addDays(now.date, ((wanted - noon(now.date).getUTCDay() + 6) % 7) + 1);
};
const readTime = (text) => {
  const m = String(text || '').toLowerCase().replace(/\./g, '').match(/(\d{1,2})(?:[:h](\d{2}))?\s*(am|pm)?/);
  if (!m || Number(m[1]) > 23 || Number(m[2] || 0) > 59) return null;
  let h = Number(m[1]);
  if (m[3] === 'pm' && h < 12) h += 12;
  if (m[3] === 'am' && h === 12) h = 0;
  if (!m[3] && !m[2] && h >= 1 && h <= 6) h += 12; // "at 6" means the evening
  return h * 60 + Number(m[2] || 0);
};
const say = (answer, more = {}) => JSON.stringify({ booked: false, ...more, answer });
const before = pending('bookings_pending');
const confirmed = query.confirmed === true && before && before.run !== run;
const people = Number(query.people) || (before && before.people) || 0;
const date = readDay(query.day) || (before && before.date) || '';
const time = readTime(query.time) ?? (before ? before.time : null);
const given = /^(customer|guest|unknown|none|name|n\/?a)$/i.test(String(query.name || '').trim()) ? '' : query.name;
const name = String(given || (before && before.name) || '').replace(/[^\p{L}' -]/gu, '').trim().slice(0, 40);
if (people && people < 6) return say('Groups of fewer than 6 people do not need a reservation. You can just come in.');
if (people > 14) return say('I can book up to 14 people. For a bigger group, I can open a ticket for a manager.');
// Details are kept, so the customer can give them one by one.
remember('bookings_pending', { people, date, time, name });
const missing = [[people, 'how many people'], [date, 'which day'], [time !== null, 'what time'], [name, 'the name for the booking']].filter(([ok]) => !ok).map(([, q]) => q);
if (missing.length) return say(`To book a table, please tell me ${missing.join(' and ')}.`, { missing });
const [open, close] = hours(date);
if (date < now.date || (date === now.date && time <= now.minutes)) return say('That time has already passed. Which day and time would you like?');
if (date > addDays(now.date, 60)) return say('I can only book up to 60 days ahead. Which day would you like?');
if (time < open || time > close - 60) return say(`On ${spoken(date)}, I can book from ${clock(open)} to ${clock(close - 60)}. What time would you like?`);
const taken = (store.bookings || []).filter((b) => b.date === date && Math.abs(b.time - time) < 120).length;
if (taken >= 2) return say(`Sorry, both group tables are taken on ${spoken(date)} at ${clock(time)}. Would you like another time?`);
const summary = `a table for ${people} on ${spoken(date)} at ${clock(time)}, under the name ${name}`;
const same = before && before.people === people && before.date === date && before.time === time && norm(before.name) === norm(name) && before.asked;
if (!confirmed || !same) {
  remember('bookings_pending', { people, date, time, name, asked: true });
  return say(`I have ${summary}. Shall I book it?`, { needs_confirmation: true });
}
const number = add('bookings', { people, date, time, name });
remember('bookings_pending', null);
return JSON.stringify({ booked: true, booking_number: number, people, date, time: clock(time), name,
  answer: `Done. I booked ${summary}. Your booking number is ${number}. We hold the table for 15 minutes.` });

//--- recommend_product
const budget = Number(query.max_price) || Infinity;
const wanted = norm(query.category);
const fits = MENU.items.filter((i) => i.stock > 0 && i.price <= budget && (!wanted || wanted === 'all' || norm(i.category) === wanted))
  .sort((a, b) => b.price - a.price).slice(0, 2);
if (!fits.length) return JSON.stringify({ error: 'nothing fits', answer: 'I have nothing that fits that. Would you like a different budget or category?' });
return JSON.stringify({ products: fits.map((i) => i.name),
  answer: `I suggest the ${fits.map((i) => `${i.name} for ${i.price.toFixed(2)} euros`).join(', or the ')}.` });

//--- check_weather
// Open-Meteo is free and needs no key. Only these coordinates (Paris) are sent, nothing about the customer.
const url = 'https://api.open-meteo.com/v1/forecast?latitude=48.85&longitude=2.35&current=temperature_2m,precipitation,wind_speed_10m';
try {
  const w = (await helpers.httpRequest({ url, json: true, timeout: 8000 })).current;
  const degrees = Math.round(w.temperature_2m);
  const good = degrees >= 15 && w.precipitation === 0 && w.wind_speed_10m < 30;
  const why = w.precipitation > 0 ? 'it is raining' : degrees < 15 ? 'it is cold' : 'it is windy';
  return JSON.stringify({ degrees, rain_mm: w.precipitation, wind_kmh: w.wind_speed_10m, terrace: good,
    answer: `It is ${degrees} degrees now. ` + (good ? 'It is a good time for the terrace.' : `I suggest a table inside, because ${why}. A warm coffee would be nice.`) });
} catch (error) {
  return JSON.stringify({ error: 'weather service not reachable', answer: 'I can\'t check the weather right now.' });
}
