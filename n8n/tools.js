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
for (const wanted of query.items || []) {
  const item = findItem(wanted.name);
  const quantity = Number(wanted.quantity);
  if (!item) problems.push(`${wanted.name} is not on the menu`);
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
