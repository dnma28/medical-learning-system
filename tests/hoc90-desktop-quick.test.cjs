const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname,
  "../src/medical_learning_system/desktop/index.html"), "utf8");
const script = html.match(/<script>([\s\S]+)<\/script>/)[1];
const eventBinding = script.lastIndexOf('for (const tab of document.querySelectorAll("nav button"))');

function setup() {
  const context = vm.createContext({
    document: {getElementById: () => ({})},
    localStorage: {getItem: () => null, setItem: () => {}},
    crypto: require("node:crypto").webcrypto,
  });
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
