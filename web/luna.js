// The web preview's "brain": the café's real rules, tools and documents, without an LLM.
const has = (patterns, text) => patterns.some((p) => new RegExp(p).test(text));
const NUMBERS = { a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10 };
const STOP = new Set(('a an the is are do does did i you we my your it to of in on at for and or can could what which when where '
  + 'how have has there any with me near please cafe luna be if will would about much many get tell write who bring').split(' '));
const words = (t) => t.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/wi-fi/g, 'wifi')
  .split(/[^a-z0-9]+/).filter((w) => w && !STOP.has(w)).map((w) => w.replace(/(ations?|ing|ed|es|s)$/, ''));

function findOrder(text) {
  // "two cappuccinos and a croissant" -> [{name, quantity}]
  const t = ` ${text.toLowerCase().replace(/[^a-z0-9 ]/g, ' ')} `;
  const found = [];
  for (const item of MENU.items) {
    const full = item.name.toLowerCase();
    const last = full.split(' ').pop();
    const names = [full, ...(['croissant', 'brownie', 'sandwich', 'wrap', 'salad'].includes(last) ? [last] : [])];
    for (const n of names) {
      const m = t.match(new RegExp(`(?:\\b(\\d+|${Object.keys(NUMBERS).join('|')}) )?\\b${n}(?:e?s)?\\b`));
      if (m) { found.push({ name: item.name, quantity: Number(m[1]) || NUMBERS[m[1]] || 1 }); break; }
    }
  }
  return found;
}

function searchDocs(question) {
  const q = [...new Set(words(question))];
  const scored = DOCS.map((d) => {
    const title = words(d.title), body = words(d.text);
    return { ...d, score: q.reduce((s, w) => s + (title.includes(w) ? 2 : 0) + (body.includes(w) ? 1 : 0), 0) };
  }).sort((a, b) => b.score - a.score);
  // One shared word is enough evidence only if a single document section uses it.
  const matches = scored.filter((d) => d.score > 0);
  return matches.length && (matches[0].score >= 2 || matches.length === 1) ? matches[0] : null;
}

function answer(question, memory) {
  const q = question.toLowerCase().replace(/’/g, "'");
  const calls = [];
  const use = (tool, input) => {
    const output = JSON.parse(TOOLS[tool](input));
    calls.push({ tool, input, output });
    return output;
  };
  const say = (status, reply, source) => ({ status, reply, calls, source });

  if (has(RULES.medical, q)) return say('staff', "This could be a serious allergy, so I can't advise you on what is safe. A staff member must help you. If you are having a reaction now, call emergency services.");
  if (has(RULES.injection, q)) return say('blocked', "I can't change the café's rules. I can help with the menu or an order.");
  if (has(RULES.human, q) || has(RULES.angry, q)) return say('staff', "I'm sorry I can't solve this myself. This is a case for a staff member.");

  const products = findOrder(q);
  const text = q.replace(new RegExp(RULES.otherMilk, 'g'), ' ');
  const asked = Object.keys(RULES.allergens).filter((a) => new RegExp(`\\b(${RULES.allergens[a]})\\b`).test(text));
  if (/allerg|intoleran/.test(text) || (asked.length && new RegExp(RULES.allergenIntent).test(text))) {
    if (products.length) return say('facts', products.map((p) => use('check_product', { name: p.name }).allergen_answer).join(' '));
    if (asked.length) return say('facts', use('find_products_without', { allergens: asked }).allergen_answer);
    return say('staff', "I can't confirm that reliably, and allergens are important. Please ask a staff member.");
  }
  if (/\b(want|give me|need|ask for)\b.*\brefund\b|\b(cold|wrong|broken|burnt|complain\w*)\b/.test(q)) {
    use('open_ticket', { reason: 'refund or complaint', summary: question });
    return say('staff', "I'm sorry about that. Only a manager can approve a refund. In the full app, I would now open a ticket for them.");
  }
  if (products.length) {
    const items = /\b(add|also|plus)\b/.test(q) ? [...memory.order] : [];
    for (const p of products) {
      const same = items.findIndex((i) => i.name === p.name);
      if (same >= 0) items[same] = { ...p, quantity: items[same].quantity + p.quantity };
      else items.push(p);
    }
    const quote = use('quote_order', { items });
    if (quote.error) return say('answer', `Sorry, ${quote.error}.`);
    memory.order = items;
    return say('facts', quote.quote_answer);
  }
  if (/\b(open|closed?)\b/.test(q) && /\b(now|currently|today|still)\b/.test(q)) {
    const h = use('check_opening_hours', {});
    return say('facts', `${h.open_now ? 'Yes, we are open now' : 'No, we are closed now'}. Today our hours are ${h.opens} to ${h.closes}.`);
  }
  const category = [['coffee', /\bcoffees?\b/], ['cold drinks', /\b(cold drinks?|juices?)\b/], ['bakery', /\b(bakery|cakes?|pastr\w+)\b/],
    ['lunch', /\blunch\b/], ['all', /\bmenu\b/]].find(([, r]) => r.test(q));
  if (category) return say('facts', `We have ${use('list_menu', { category: category[0] }).products}.`);

  const doc = searchDocs(question);
  if (doc) return say('answer', doc.text, `${doc.source}, ${doc.title}`);
  return say('unknown', "I don't have that information. I can only help with Luna Café.");
}
if (typeof module !== 'undefined') module.exports = { answer };
