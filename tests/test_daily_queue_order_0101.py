"""Daily and execution-list display order regression (no game access)."""
from pathlib import Path
import shutil
import subprocess
import unittest

JS = Path(__file__).resolve().parents[1] / "lanyue/static/studio.js"

class DailyQueueOrderTests(unittest.TestCase):
    def test_shared_display_sort_and_selection(self):
        source = JS.read_text(encoding="utf-8")
        self.assertIn("const sorted=sortDailyTasks(tasks);", source)
        self.assertIn("return sortDailyTasks(desk.tasks.filter(t=>keys.has(t.key)));", source)
        self.assertIn("const savedPlanKeys=queueKeys;", source)

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable")
    def test_actual_js_filters_without_reordering_catalog_ties_or_saved_plan(self):
        source = JS.read_text(encoding="utf-8")
        definitions = source[source.index("  const routineOrder=new Map("):source.index("  const onDailyTab=")]
        functions = source[source.index("  function queueKeys()"):source.index("  const scopeTasks=")]
        script = r"""
const assert=require('node:assert/strict');
const keys=['RUN_LIVENESS','RUN_FOREST','RUN_FLUSHOU','RUN_Z_OTHER','RUN_A_OTHER','RUN_WEEKEND_ONLINE','RUN_STAR_MAZE','RUN_ELITE_FREE','RUN_RIVER_ROB','RUN_CELEBRATION','RUN_ARENA','RUN_PET_ARENA'];
const desk={tasks:keys.map(key=>({key,group_id:key==='RUN_CELEBRATION'?'limited-events':'daily'})),plan:new Set([...keys].reverse().filter(k=>k!=='RUN_PET_ARENA').concat('UNKNOWN'))};
const runtime={boot:{engine:{execution_order:{prepare:['RUN_FLUSHOU'],finish:['RUN_LIVENESS','RUN_WEEKEND_ONLINE']}}}};
const blocked=k=>k==='RUN_CELEBRATION';
const findTask=k=>desk.tasks.find(t=>t.key===k);
const timedTask=t=>t.group_id==='limited-events';
""" + definitions + functions + r"""
const before=[...desk.plan];
const expected=sortDailyTasks(desk.tasks).filter(t=>desk.plan.has(t.key)&&!blocked(t.key)).map(t=>t.key);
assert.deepEqual(queueRows().map(t=>t.key),expected);
assert.deepEqual(expected,['RUN_FLUSHOU','RUN_ARENA','RUN_FOREST','RUN_Z_OTHER','RUN_A_OTHER','RUN_ELITE_FREE','RUN_WEEKEND_ONLINE','RUN_LIVENESS','RUN_RIVER_ROB','RUN_STAR_MAZE']);
assert.deepEqual([...desk.plan],before);
assert.deepEqual(queueKeys(),before.filter(k=>findTask(k)&&!blocked(k)));
desk.plan.clear();assert.deepEqual(queueRows(),[]);
"""
        result = subprocess.run([shutil.which("node"), "-"], input=script, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
