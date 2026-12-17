const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname,
  "../src/medical_learning_system/desktop/index.html"), "utf8");
const roadmapScript = fs.readFileSync(path.join(__dirname,
  "../src/medical_learning_system/desktop/roadmap.js"), "utf8");
const script = html.match(/<script>([\s\S]+)<\/script>/)[1];
const eventBinding = script.lastIndexOf('for (const tab of document.querySelectorAll("nav button"))');

function setup() {
  const context = vm.createContext({
    document: {getElementById: () => ({})},
    localStorage: {getItem: () => null, setItem: () => {}},
    crypto: require("node:crypto").webcrypto,
  });
  vm.runInContext(roadmapScript, context);
  vm.runInContext(script.slice(0, eventBinding), context);
  return code => vm.runInContext(code, context);
}

test("45-minute timing keeps two phases within the existing explanation stage", () => {
  const run = setup();
  assert.equal(run(`
    const quick = createSession({id: "book"}, undefined, "quick");
    timerFor(quick).minutes.reduce((a,b) => a+b, 0);
  `), 45);
  assert.equal(run(`
    quick.stage = 2;
    inAnalogyStage(quick) && timerFor(quick).minutes[timerIndex(quick)];
  `), 8);
  assert.equal(run(`
    quick.timer.startedAt = 100;
    pauseTimer(quick, 600);
    quick.analogyConfirmed = true;
    quick.timer.elapsed[2] === 500 && timerFor(quick).minutes[timerIndex(quick)];
  `), 15);
  assert.equal(run(`
    const standard = createSession({id: "standard"});
    timerFor(standard).minutes.reduce((a,b) => a+b, 0);
  `), 90);
});

test("quick review preserves the day-one due date when early and schedules day seven", () => {
  const run = setup();
  assert.equal(run(`
    const source = {id: "book"};
    const first = createSession(source, undefined, "quick");
    first.result = "self-reported";
    scheduleReview(first, 1000);
    first.dueAt === 1000 + day;
  `), true);
  assert.equal(run(`
    const early = createSession(source, first);
    early.result = "self-reported";
    scheduleReview(early, 1000 + minute);
    early.dueAt === first.dueAt && early.stage === 3 && timerFor(early).minutes[4] === 5;
  `), true);
  assert.equal(run(`
    const onTime = createSession(source, early);
    onTime.result = "self-reported";
    scheduleReview(onTime, first.dueAt);
    onTime.dueAt === 1000 + 7 * day;
  `), true);
  assert.equal(run(`
    const failed = createSession(source, onTime);
    failed.result = "gap";
    scheduleReview(failed, onTime.dueAt);
    failed.reviewLevel === 0 && failed.dueAt === onTime.dueAt + day;
  `), true);
  assert.equal(run(`
    const completed = createSession(source, onTime);
    completed.result = "self-reported";
    scheduleReview(completed, onTime.dueAt);
    completed.reviewLevel === 2 && completed.dueAt === undefined;
  `), true);
});


test("home prioritizes an unfinished checkpoint, then a due gap, then an upcoming lesson", () => {
  const run = setup();
  assert.equal(run(`
    const now = 1000;
    const normal = {id:"review", sourceId:"a", stage:4, result:"self-reported", dueAt:900};
    const gap = {id:"gap", sourceId:"b", stage:4, result:"gap", dueAt:950};
    const open = {id:"draft", sourceId:"c", stage:2};
    state.sessions = [normal, gap, open];
    recommendNext(state, now).session.id;
  `), "draft");
  assert.equal(run(`state.sessions.pop(); recommendNext(state, now).session.id;`), "gap");
  assert.equal(run(`
    gap.dueAt = 1100;
    recommendNext(state, now).session.id;
  `), "review");
  assert.equal(run(`
    state.sessions.push({...normal, id:"new", dueAt:1200});
    recommendNext(state, now).topic.id;
  `), "units");
});

test("a guided review preserves its topic and advances only on an explicit self-check", () => {
  const run = setup();
  assert.equal(run(`
    const source = {id:"starter-units"};
    const first = createSession(source, null, "quick");
    first.guideId = "units";
    first.stage = 4;
    first.result = "gap";
    first.dueAt = 1000;
    recommendNext(state, 900).kind;
  `), "practice");
  assert.equal(run(`roadmapChecked(state.sessions).has("units");`), false);
  assert.equal(run(`
    const review = createSession(source, first);
    review.guideId;
  `), "units");
  assert.equal(run(`
    review.stage = 4;
    review.dueAt = 1500;
    review.result = "self-reported";
    recommendNext(state, 1200).topic.id;
  `), "graphs");
});

test("guided gap review targets the recorded skill and rotates the next scenario", () => {
  const run = setup();
  assert.equal(run(`
    const topic = roadmapTopics.find(item => item.id === "torque");
    const source = {id:"physics"};
    const first = createSession(source, null, "quick");
    first.guideId = "torque";
    first.gapFocus = "arm";
    const review = createSession(source, first);
    const prompt = guidedReviewPrompt(review, topic);
    review.reviewFocus = prompt.focus;
    prompt.focus;
  `), "arm");
  assert.equal(run(`
    review.gapFocus = "arm";
    const again = createSession(source, review);
    guidedReviewPrompt(again, topic).focus === "arm";
  `), false);
});

test("two guided topics using the same textbook excerpt keep independent review queues", () => {
  const run = setup();
  assert.equal(run(`
    const source = {id:"physics"};
    const first = createSession(source, null, "quick");
    first.guideId = "torque";
    first.stage = 4;
    first.dueAt = 1000;
    const second = createSession(source, null, "quick");
    second.guideId = "motor";
    second.stage = 4;
    second.dueAt = 1200;
    latestReviewSessions(state.sessions).length;
  `), 2);
  assert.equal(run(`recommendNext(state, 1100).session.guideId;`), "torque");
});

test("handoff keeps complete source labels without copying textbook passages", () => {
  const run = setup();
  const contents = run(`
    const source = {
      id:"s", topic:"Lực", book:"Sách gốc", edition:"3e", chapter:"§2", page:"21",
      url:"https://drive.google.com/file/d/example1/view", passage:"TEST-PRIVATE-PASSAGE",
      locator:{page:26, blocks:[0, 2]}
    };
    const session = {goal:"Giải thích cánh tay đòn", result:"gap", gap:"Chưa xác định đường tác dụng"};
    handoffPrompt(session, source) + handoffNotes(session, source);
  `);
  assert.match(contents, /3e · §2 · 21 · Trang PDF 26 · Khối 0, 2/);
  assert.match(contents, /Chưa xác định đường tác dụng/);
  assert.doesNotMatch(contents, /TEST-PRIVATE-PASSAGE/);
});

test("Anki export keeps one UTF-8 record and escapes HTML and separators", () => {
  const run = setup();
  const contents = run(`
    ankiNote('# Câu hỏi "A"\\t<lực>', "B & C\\nTiếp", {
      id:"s", topic:"Lực", book:"Sách gốc", edition:"3e", chapter:"§2", page:"21"
    });
  `);
  const lines = contents.trimEnd().split("\n");
  assert.equal(lines[0], "#separator:Tab");
  assert.equal(lines[1], "#html:true");
  assert.equal(lines[3], "#columns:Front\tBack");
  assert.equal(lines.length, 5);
  assert.deepEqual(lines[4].split("\t"), [
    "&#35; Câu hỏi &quot;A&quot; &lt;lực&gt;", "B &amp; C<br>Tiếp<br><br>Nguồn · Sách gốc · 3e · §2 · 21"
  ]);
});

test("a note from an external app starts a check without marking the learner as proficient", () => {
  const run = setup();
  assert.equal(run(`
    const source = {id:"physics"};
    const first = createSession(source, null, "quick");
    first.guideId = "torque";
    first.stage = 4;
    first.result = "gap";
    first.dueAt = 1200;
    const again = externalFollowup(source, first, "Cần thử một trục khác");
    const duplicate = externalFollowup(source, first, "Ghi chép khác");
    again === duplicate && again.externalNote === "Cần thử một trục khác"
      && again.stage === 3 && again.result === "" && first.dueAt === 1200 && first.result === "gap"
      && !roadmapChecked(state.sessions).has("torque");
  `), true);
});

test("every foundation topic has a complete lesson and a section-level source", () => {
  const run = setup();
  assert.equal(run(`
    roadmapTopics.length === 8 && roadmapTopics.every(topic =>
      topic.practice.split("\\n\\n").length === 3 && topic.hints.length === 4
      && topic.transfer && topic.solution && topic.reference[1].includes("/pages/"));
  `), true);
});

test("a motor block assembles prerequisites once in order and keeps checks separate", () => {
  const run = setup();
  assert.equal(run(`
    const motor = roadmapTopics.find(topic => topic.id === "motor");
    const block = knowledgeBlock(motor, new Set(["units"]));
    block.prerequisites.map(entry => entry.topic.id).join(",");
  `), "anatomy,units,torque,graphs,homeostasis");
  assert.equal(run(`block.prerequisites.filter(entry => entry.checked).map(entry => entry.topic.id).join(",");`), "units");
  assert.equal(run(`
    const concentration = roadmapTopics.find(topic => topic.id === "concentration");
    knowledgeBlock(concentration, new Set()).leadsTo.map(topic => topic.id).join(",");
  `), "membrane");
});
