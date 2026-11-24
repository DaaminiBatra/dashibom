// Demo mode: the whole app runs on sample data in the browser, with no
// account and no server. Lets reviewers try Dashibom instantly.

const now = () => new Date().toISOString()
const daysAgo = (d) => new Date(Date.now() - d * 864e5).toISOString()
const wait = (ms = 350) => new Promise((r) => setTimeout(r, ms))
let seq = 100

const lifeCard = (id, front, back, extra) => ({
  id, source: 'life', front, back, prior_known: false, reps: 1, due_at: now(), extra,
})

const state = {
  profile: { id: 'demo', display_name: 'Demo learner', completed_level: 4, gap_months: 14,
             consent_at: now(), theta: 0.4 },
  cards: [
    lifeCard('c1', '오늘 회의가 정말 길었어요.', 'The meeting was really long today.', {
      romanization: 'oneul hoeui-ga jeongmal gireosseoyo',
      parts: [{ korean: '오늘', meaning: 'today' }, { korean: '회의가', meaning: 'the meeting (subject)' },
              { korean: '정말', meaning: 'really' }, { korean: '길었어요', meaning: 'was long (polite past)' }],
      mnemonic: '회의 (hoe-ui): "who-we" are all stuck in the meeting.',
      note: 'Polite -어요 ending: right for a colleague.',
      context: 'Aaj meeting bahut lambi thi', relationship: 'colleague', politeness: 'polite',
      captured_at: daysAgo(3) }),
    lifeCard('c2', '밥 먹었어?', 'Did you eat?', {
      romanization: 'bap meogeosseo?',
      parts: [{ korean: '밥', meaning: 'rice / a meal' }, { korean: '먹었어?', meaning: 'did (you) eat? (casual)' }],
      mnemonic: '밥 (bap): a bowl of rice says "bap!" when you drop it.',
      note: 'Casual 반말: fine with a sibling.',
      context: 'Khaana kha liya?', relationship: 'sibling', politeness: 'casual', captured_at: daysAgo(2) }),
    { id: 'c3', source: 'textbook', front: '약속', back: 'appointment / promise', prior_known: true,
      reps: 0, due_at: now(), extra: { kind: 'vocab', level: 2, lesson: 3, title: '음식', level_name: 'Sejong Korean 2 · Lesson 3 · 음식' } },
    { id: 'c4', source: 'textbook', front: '잊어버리다', back: 'to forget', prior_known: true,
      reps: 0, due_at: now(), extra: { kind: 'vocab', level: 3, lesson: 11, title: '날씨', level_name: 'Sejong Korean 3 · Lesson 11 · 날씨' } },
    { id: 'c5', source: 'textbook', front: '-게 되다', back: 'end up / come to (do)', prior_known: true,
      reps: 0, due_at: now(), extra: { kind: 'grammar', level: 4, lesson: 2, title: '외국 생활', level_name: 'Sejong Korean 4 · Lesson 2 · 외국 생활' } },
  ],
  moments: [
    { id: 'm1', status: 'pending', text: 'I’ll send the file after lunch', relationship: 'manager',
      capture_channel: 'watch', rank_score: 0.82, created_at: daysAgo(0.1),
      lesson: { korean: '점심 후에 파일을 보내 드리겠습니다.', meaning: 'I will send you the file after lunch.',
        romanization: 'jeomsim hu-e pail-eul bonae deurigetseumnida', politeness: 'formal',
        target_politeness: 'formal', new_words: ['드리다'], checks_passed: true,
        parts: [{ korean: '점심 후에', meaning: 'after lunch' }, { korean: '파일을', meaning: 'the file (object)' },
                { korean: '보내 드리겠습니다', meaning: 'will send (humbly, formal)' }],
        mnemonic: '드리다 (deu-ri-da): you "dree" (deliver) it with both hands to your boss.',
        note: 'Formal -습니다 with 드리다 because you are speaking to your manager.',
        agent_trace: [
          { step: 0, action: 'draft', korean: '점심 후에 파일 보낼게요.', detected_politeness: 'polite',
            problems: ['The speech level is polite but must be formal; change the sentence ending.'] },
          { step: 1, action: 'revise', korean: '점심 후에 파일을 보내 드리겠습니다.',
            detected_politeness: 'formal', problems: [] }] } },
    { id: 'm2', status: 'pending', text: 'Metro mein aaj bahut bheed thi', relationship: 'self',
      capture_channel: 'phone', rank_score: 0.71, created_at: daysAgo(0.3),
      lesson: { korean: '오늘 지하철이 너무 복잡했어.', meaning: 'The metro was so crowded today.',
        romanization: 'oneul jihacheol-i neomu bokjaphaesseo', politeness: 'casual',
        target_politeness: 'casual', new_words: [], checks_passed: true,
        parts: [{ korean: '지하철이', meaning: 'the subway (subject)' }, { korean: '너무', meaning: 'too / so' },
                { korean: '복잡했어', meaning: 'was crowded (casual past)' }],
        mnemonic: '복잡 (bok-jap): so packed you get "bopped and jabbed".',
        note: '복잡하다 means both "crowded" and "complicated".',
        agent_trace: [{ step: 0, action: 'draft', korean: '오늘 지하철이 너무 복잡했어.',
          detected_politeness: 'casual', problems: [] }] } },
  ],
}

const RUST_ITEMS = [
  ['물', 'water', 1], ['친구', 'friend', 1], ['날씨', 'weather', 2], ['기다리다', 'to wait', 2],
  ['회의', 'meeting', 3], ['잊어버리다', 'to forget', 3], ['결정하다', 'to decide', 4],
  ['포기하다', 'to give up', 4], 
].map(([korean, meaning, level], i) => ({ id: `d${i}`, korean, meaning, level, kind: 'vocab' }))
let rust = null

function rustOptions(item) {
  const others = RUST_ITEMS.filter((x) => x.id !== item.id).map((x) => x.meaning)
  const pick = others.sort(() => Math.random() - 0.5).slice(0, 3)
  return [...pick, item.meaning].sort(() => Math.random() - 0.5)
}

const DECK_NAMES = { life: 'From my day', webtoon: 'Webtoon', level1: 'Sejong Korean 1', level2: 'Sejong Korean 2',
  level3: 'Sejong Korean 3', level4: 'Sejong Korean 4' }
const deckOf = (c) => (c.source === 'life' || c.source === 'webtoon' ? c.source : `level${c.extra?.level || 1}`)

export const demoApi = {
  async me() { return state.profile },
  async setup(b) { Object.assign(state.profile, b); return { ok: true } },
  async captureToken() { return { token: 'dsb_demo_token_not_real' } },
  async deleteData() { return { ok: true } },
  async rustStart() {
    rust = { i: 0, answers: [] }
    const item = RUST_ITEMS[0]
    return { session_id: 'demo', item: { ...item, options: rustOptions(item) },
             n_answered: 0, max_items: RUST_ITEMS.length }
  },
  async rustAnswer(_sid, item_id, choice) {
    await wait(150)
    const item = RUST_ITEMS.find((x) => x.id === item_id)
    const correct = choice === item.meaning
    rust.answers.push({ level: item.level, correct })
    rust.i += 1
    const feedback = { correct, answer: item.meaning }
    if (rust.i >= RUST_ITEMS.length) {
      const by_level = {}
      for (let l = 1; l <= 4; l++) {
        const a = rust.answers.filter((x) => x.level === l)
        by_level[l] = { name: `Sejong Korean ${l}`,
          estimated_retained: a.length ? a.filter((x) => x.correct).length / a.length : 0 }
      }
      return { done: true, feedback, cards_created: 150,
               result: { by_level, n_answered: RUST_ITEMS.length } }
    }
    const next = RUST_ITEMS[rust.i]
    return { done: false, feedback, item: { ...next, options: rustOptions(next) },
             n_answered: rust.i, max_items: RUST_ITEMS.length }
  },
  async addMoment(text, relationship, channel = 'phone') {
    await wait(900)
    const m = { id: `m${seq++}`, status: 'pending', text, relationship, capture_channel: channel,
      rank_score: 0.6, created_at: now(),
      lesson: { korean: '(Demo) 다시 봄에 오신 걸 환영해요!', meaning: 'In the real app, your sentence becomes Korean here.',
        romanization: 'dasi bom-e osin geol hwanyeonghaeyo', politeness: 'polite',
        target_politeness: 'polite', new_words: [], checks_passed: true, parts: [],
        mnemonic: 'Sign up to see your own moments turned into Korean.', note: 'Demo mode uses sample lessons.',
        agent_trace: [] } }
    state.moments.unshift(m)
    return m
  },
  async moment(id) { return state.moments.find((x) => x.id === id) },
  async moments(status = 'pending') { return state.moments.filter((m) => m.status === status) },
  async decide(id, approve) {
    const m = state.moments.find((x) => x.id === id)
    m.status = approve ? 'approved' : 'rejected'
    if (approve) {
      state.cards.unshift(lifeCard(`c${seq++}`, m.lesson.korean, m.lesson.meaning, {
        ...m.lesson, context: m.text, relationship: m.relationship, captured_at: m.created_at }))
    }
    return { status: m.status }
  },
  async retryMoment(id) { return state.moments.find((x) => x.id === id) },
  async transcribe(_blob, lang) {
    await wait(600)
    return lang === 'ko' ? { text: '오늘 회의가 정말 길었어' } : { text: 'Aaj office mein bahut kaam tha' }
  },
  async speakScore(target) {
    await wait(300)
    const t = [...target].filter((c) => c >= '가' && c <= '힣')
    const alignment = t.map((c, i) => (i === t.length - 1
      ? { op: 'missing', target: c, heard: '' } : { op: 'match', target: c, heard: c }))
    return { score: 86, verdict: 'Nearly there', heard: t.slice(0, -1).join(''), alignment,
             hints: [`“${t[t.length - 1]}” was not heard. Say every syllable, even at the end.`] }
  },
  async speakCheck(korean) {
    await wait(700)
    return { korean, score: 72, is_correct: false, your_politeness: 'casual', target_politeness: 'polite',
      understood_as: 'I like spicy food.', corrected: '저는 매운 음식을 좋아해요.',
      natural: '저는 매운 걸 좋아해요.', praise: 'Good choice of 좋아하다.',
      errors: [{ type: 'particle', wrong: '음식', fix: '음식을', why: 'The thing you like takes the object marker 을.' },
               { type: 'politeness', wrong: 'Casual (반말)', fix: 'Polite (해요체)', why: 'Use the polite form with a colleague.' }] }
  },
  async webtoonRead() {
    await wait(900)
    const w = (text, lemmas, gl = {}) => ({ text, lemmas, new: Object.keys(gl), glosses: gl, parts: [] })
    return {
      known_ratio: 0.82, new_words: ['당장', '설마'],
      verdict: 'A good level for you: a few new words.',
      lines: [
        { text: '설마 벌써 잊어버린 거야?', translation: 'Don’t tell me you already forgot?',
          words: [{ ...w('설마', ['설마'], { 설마: 'surely not, no way' }), dictionary: { 설마: { found: true, meanings: ['surely not'] } } }, w('벌써', ['벌써']),
                  w('잊어버린', ['잊어버리다']), w('거야?', ['것'])] },
        { text: '아니, 당장 갈게!', translation: 'No, I’m coming right now!',
          words: [w('아니,', ['아니']), w('당장', ['당장'], { 당장: 'right away, immediately' }), w('갈게!', ['가다'])] },
      ],
    }
  },
  async voiceEnroll(blobs) {
    await wait(500)
    return { version: 1, vector: Array(76).fill(0.1), threshold: 0.8, clips: blobs.length }
  },
  async listenChunk() {
    await wait(700)
    return { kept_seconds: 12.4, dropped_seconds: 5.1, transcript: 'haan main report shaam tak bhej dungi, and chai break at four?',
      suggestions: [{ text: 'I’ll send the report by evening.', relationship: 'manager', why: 'work update' },
                    { text: 'Shall we take a chai break at four?', relationship: 'colleague', why: 'everyday invite' }] }
  },
  async webtoonSave() { await wait(200); return { saved: true, duplicate: false } },
  async dueCards(deck, ahead, lessons) {
    const inDeck = state.cards.filter((c) => (!deck || deckOf(c) === deck)
      && (!lessons?.length || lessons.includes(c.extra?.lesson))).sort((a, b) => new Date(a.due_at) - new Date(b.due_at))
    const due = inDeck.filter((c) => new Date(c.due_at) <= new Date())
    return (due.length || !deck || !ahead ? due : inDeck).slice(0, 30)
  },
  async decks() {
    const m = new Map()
    for (const c of state.cards) {
      const id = deckOf(c)
      const d = m.get(id) || { id, name: DECK_NAMES[id] || id, due: 0, total: 0 }
      const isDue = new Date(c.due_at) <= new Date() ? 1 : 0
      d.total += 1; d.due += isDue
      if (c.source === 'textbook' && c.extra?.lesson) {
        d.lessons = d.lessons || []
        let l = d.lessons.find((x) => x.lesson === c.extra.lesson)
        if (!l) { l = { lesson: c.extra.lesson, title: c.extra.title || '', due: 0, total: 0 }; d.lessons.push(l) }
        l.total += 1; l.due += isDue
        d.lessons.sort((a, b) => a.lesson - b.lesson)
      }
      m.set(id, d)
    }
    return Object.keys(DECK_NAMES).filter((k) => m.has(k)).map((k) => m.get(k))
  },
  async review(id, grade) {
    const c = state.cards.find((x) => x.id === id)
    const days = [0, 0.01, 2, 4, 9][grade]
    c.due_at = new Date(Date.now() + days * 864e5).toISOString()
    return { next_due: c.due_at, stability_days: days }
  },
  async stats() {
    return {
      sample: true,
      cards: { total: 152, due_now: 7, by_source: { life: 14, textbook: 138, webtoon: 0 } },
      reviews: 286,
      retention_by_source: { life: { n: 61, recall_rate: 0.87 }, textbook: { n: 174, recall_rate: 0.79 },
                             webtoon: { n: 0, recall_rate: null } },
      retention_rusty_vs_new: { rusty: { n: 160, recall_rate: 0.84 }, new: { n: 75, recall_rate: 0.74 } },
      memory_model: { status: 'ok', n_train: 200, n_test: 86,
        fsrs: { log_loss: 0.452, auc: 0.66 }, dashibom: { log_loss: 0.418, auc: 0.72 },
        coefficients: { source_life: 0.31, prior_known: 0.27 } },
      agent: { lessons: 22, first_draft_passed: 15, passed_after_agent: 21 },
      moments: { pending: 2, approved: 14, rejected: 6, failed: 0 },
      nudges: { sent: 30, response_rate_by_policy: { bandit: { n: 15, recall_rate: 0.6 },
                                                     fixed: { n: 15, recall_rate: 0.33 } },
                response_rate_by_hour: {} },
      speaking: { available: true, say: { n: 34, first_avg: 64, recent_avg: 83 },
                  free: { n: 12, first_avg: 58, recent_avg: 74 } },
      rust_check: { by_level: { 1: { name: 'Sejong Korean 1', estimated_retained: 0.95 },
        2: { name: 'Sejong Korean 2', estimated_retained: 0.86 }, 3: { name: 'Sejong Korean 3', estimated_retained: 0.68 },
        4: { name: 'Sejong Korean 4', estimated_retained: 0.47 } } },
    }
  },
  async exportCsv() { return 'reviewed_at,card_id,grade\n(demo has no real data)\n' },
  async pushKey() { return { public_key: '' } },
  async subscribe() { return { ok: true } },
  async nudgeOpened() { return { ok: true } },
}
