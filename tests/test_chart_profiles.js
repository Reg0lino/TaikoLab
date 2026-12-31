const assert = require("node:assert/strict");
const p = require("../src/taikolab/ui/static/chart-profiles.js");
const catalog = JSON.parse(require("node:fs").readFileSync(0,"utf8"));
const call = catalog["Fast Punk - Phrase Calls"];
const hard = p.sectionPatch(call,"hard");
const oni = p.sectionPatch(call,"oni");
assert.equal(hard.groove_phrase_cadence,"call_resp_8bar");
assert.equal(hard.blend_style,"adaptive");
assert.equal(hard.groove_quad_density,call.groove_quad_density_by_course.hard);
assert.ok(oni.groove_quad_density > 0);
assert.equal(p.sectionPatch(call,"ura").groove_quad_density,call.groove_quad_density_by_course.ura);
for (const key of ["bpm","start_sec","end_sec","numerator","denominator","scroll_multiplier","gogo_time","hihat_mode","target_highway_speed","include_ura","star_rating"]) {
  assert.ok(!Object.hasOwn(oni,key));
}
const legacy = p.sectionPatch({groove_triple_density_by_course:{oni:0}}, "ura");
assert.equal(legacy.groove_triple_density,0);
assert.ok(!Object.hasOwn(legacy,"density_scale"));
const old = {oni:{star_rating:9,max_nps:13,honor_section_sources:false,blend_style:"adaptive"}};
const newRules = p.mergeCourseRules(old,call.difficulty_overrides,true);
assert.equal(newRules.oni.star_rating,9);
assert.equal(newRules.oni.max_nps,13);
assert.equal(newRules.oni.honor_section_sources,false);
assert.ok(!Object.hasOwn(newRules.oni,"blend_style"));
assert.equal(old.oni.blend_style,"adaptive");
assert.equal(p.resolve("__builtin__:same",{same:1},{same:2}),1);
assert.equal(p.resolve("same",{same:1},{same:2}),2);
