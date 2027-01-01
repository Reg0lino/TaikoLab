/* One accessible, reusable visual component. No assets or external libraries. */
(function () {
  "use strict";
  function render(pattern, label) {
    const strip = document.createElement("span");
    strip.className = "dna-pattern-strip";
    strip.setAttribute("role", "img");
    strip.setAttribute("aria-label", label || [...pattern].map(n => ({D:"Don", K:"Ka", ".":"rest"}[n] || n)).join(" "));
    for (const n of pattern) {
      const dot = document.createElement("i");
      dot.className = "dna-pattern-dot " + (n === "D" ? "dna-don" : n === "K" ? "dna-ka" : "dna-rest");
      dot.setAttribute("aria-hidden", "true");
      strip.append(dot);
    }
    return strip;
  }
  function enhance() {
    for (const example of document.querySelectorAll("[data-source-pattern]")) {
      const pattern = example.dataset.sourcePattern;
      if (/^[DK]+$/.test(pattern)) example.replaceChildren(render(pattern));
    }
    // Existing examples are sourced from the existing generation rules; preserve descriptions.
    for (const example of document.querySelectorAll("[data-pattern-spec] .pattern-notes")) {
      const spec = example.closest("[data-pattern-spec]").dataset.patternSpec;
      if (!/^[ab_]+$/.test(spec)) continue;
      const pattern = spec.replace(/a/g, "D").replace(/b/g, "K").replace(/_/g, ".");
      example.replaceChildren(render(pattern));
    }
    for (const example of document.querySelectorAll(".cb-pattern")) {
      const dots = [...example.querySelectorAll(".cb-hit")];
      if (!dots.length) continue;
      const pattern = dots.map(dot => dot.classList.contains("cb-d") ? "D" : dot.classList.contains("cb-k") ? "K" : ".").join("");
      example.replaceChildren(render(pattern));
    }
  }
  function showReport(container, data) {
    const title = document.createElement("strong");
    title.textContent = "Chart DNA · " + data.difficulty.toUpperCase() + " · accepted chart";
    const info = document.createElement("p");
    info.textContent = data.total_hits + " hits · Don " + data.don + " / Ka " + data.ka +
      " · average " + data.average_nps + " NPS · peak (0.5 / 1 / 2 s): " +
      ["0.5", "1.0", "2.0"].map(k => data.peak_nps[k]).join(" / ") +
      " · longest group " + data.longest_group;
    const grid = document.createElement("div");
    grid.className = "dna-report-grid";
    const labels = { single:"Singles", double:"Doubles", triple:"Triples", quad:"Quads", mini_stream:"Mini-streams (5–7)", stream:"Streams (8+)" };
    for (const [family, label] of Object.entries(labels)) {
      const card = document.createElement("div");
      const heading = document.createElement("strong");
      heading.textContent = label + " · " + (data.groups[family] || 0);
      card.append(heading);
      const share = document.createElement("small");
      share.textContent = Math.round(100 * (data.group_hits[family] || 0) / Math.max(1, data.total_hits)) + "% of hits";
      card.append(share);
      for (const [pattern, count] of (data.top_patterns[family] || []).slice(0, 3)) {
        const line = document.createElement("div");
        line.className = "dna-report-pattern";
        line.append(render(pattern), document.createTextNode(" ×" + count));
        card.append(line);
      }
      grid.append(card);
    }
    // Keep the meter panel adjacent to Streams in the same responsive grid.
    const meterCard = document.createElement("div");
    meterCard.className = "dna-meter-card";
    const meterHeading = document.createElement("strong");
    meterHeading.textContent = "Time signatures";
    meterCard.append(meterHeading);
    const meterCaption = document.createElement("small");
    meterCaption.textContent = "Share of all chart bars · 5%+";
    meterCard.append(meterCaption);
    const totalBars = data.total_bars || 0;
    const addMeter = (label, count, detail) => {
      const row = document.createElement("div");
      row.className = "dna-meter-row";
      const name = document.createElement("span");
      name.textContent = label;
      const value = document.createElement("span");
      value.textContent = (100 * count / Math.max(1, totalBars)).toFixed(1).replace(/\.0$/, "") + "%";
      row.title = detail || count + " of " + totalBars + " bars";
      row.append(name, value);
      meterCard.append(row);
    };
    let other = 0;
    const uncommon = [];
    for (const [meter, count] of Object.entries(data.meter_bar_counts || {}).sort((a,b) => b[1]-a[1] || a[0].localeCompare(b[0]))) {
      if (count * 20 >= totalBars) addMeter(meter, count);
      else { other += count; uncommon.push(meter + ": " + count + " bars"); }
    }
    if (other) addMeter("Other (<5% each)", other, uncommon.join("; "));
    if (data.free_timing_bars) addMeter("Free timing", data.free_timing_bars);
    if (!totalBars) {
      const empty = document.createElement("small");
      empty.textContent = "No measures";
      meterCard.append(empty);
    }
    grid.append(meterCard);
    const rhythm = document.createElement("p");
    const intervals = Object.entries(data.dense_gap_quarter_beats).sort((a,b) => b[1]-a[1]).slice(0, 6);
    rhythm.textContent = "Dense intervals (quarter-note units): " +
      (intervals.map(([gap, count]) => gap + " ×" + count).join(", ") || "none") +
      " · color changes " + Math.round(data.color_change_share * 100) + "% · uneven 2:1 / 3:1 gap candidates " + data.gallop_candidates + ".";
    const foot = document.createElement("p");
    foot.textContent = "Rhythmic groups join strikes at eighth-note spacing or closer, independent of grid resolution. " +
      "Rolling triple/quad windows: " + data.overlapping_triples + "/" + data.overlapping_quads +
      " (overlapping, not separate groups).";
    if (data.unclassified_hits > 0) {
      foot.textContent += " Grouping skipped for " + data.unclassified_hits + " hits: " +
        (data.free_timing_hits || 0) + " in free-timing bars, " +
        (data.special_overlap_hits || 0) + " overlapping rolls or balloons. These hits still count toward density and color totals.";
    }
    container.replaceChildren(title, info, grid, rhythm, foot);
  }
  window.TaikoPatternVisuals = Object.freeze({ render, showReport });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", enhance, { once: true });
  else enhance();
})();
