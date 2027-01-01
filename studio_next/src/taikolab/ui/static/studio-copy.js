/* Studio-only import UI. Old Customizer and its editor event handlers stay intact. */
(() => {
  const button = document.getElementById("studioCopyWorkspace");
  const panel = document.getElementById("studioCopyDialog");
  const select = document.getElementById("studioCopySelect");
  const search = document.getElementById("studioCopySearch");
  const status = document.getElementById("studioCopyStatus");
  const open = document.getElementById("studioCopyOpen");
  const close = document.getElementById("studioCopyClose");
  let items = [], busy = false;
  function filter() {
    let previous = select.value;
    select.replaceChildren();
    for (const item of items) {
      if (!((item.label + " " + item.song_id).toLowerCase().includes(search.value.toLowerCase()))) continue;
      const opt = document.createElement("option");
      opt.value = item.song_id;
      opt.textContent = item.label + " · " + item.song_id + (item.copied ? " [Studio copy]" : "");
      select.append(opt);
    }
    if ([...select.options].some(o => o.value === previous)) select.value = previous;
    open.disabled = busy || !select.value;
  }
  async function request(url, options) {
    const response = await fetch(url, options);
    if (!response.ok) throw new Error((await response.json()).detail || "Request failed");
    return response.json();
  }
  function setBusy(value) {
    busy = value; close.disabled = value; search.disabled = value; select.disabled = value;
    open.disabled = value || !select.value; panel.setAttribute("aria-busy", String(value));
  }
  button.addEventListener("click", async () => {
    if (wavesurfer?.isPlaying()) wavesurfer.pause();
    panel.showModal(); search.value = ""; items = []; filter();
    status.textContent = "Reading reference workspaces…"; setBusy(true);
    try {
      items = (await request("/api/studio/reference-workspaces")).workspaces;
      filter(); status.textContent = items.length ? "Select a workspace to copy. Existing Studio copies are opened, never overwritten." : "No published reference workspaces found.";
    } catch (e) { status.textContent = e.message; }
    finally { setBusy(false); search.focus(); }
  });
  search.addEventListener("input", filter);
  select.addEventListener("change", filter);
  close.addEventListener("click", () => panel.close());
  panel.addEventListener("cancel", e => { if (busy) e.preventDefault(); });
  open.addEventListener("click", async () => {
    if (busy || !select.value) return;
    const id = select.value;
    setBusy(true); status.textContent = "Copying workspace and audio. Please wait…";
    try {
      const result = await request("/api/studio/reference-workspaces/copy", {
        method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({song_id:id})
      });
      panel.close();
      await switchEditor(async () => {
        await refreshSongAndProjectDropdown(result.song_id);
        await loadSong(result.song_id);
      });
      showToast(result.copied ? "Independent Studio copy created." : "Opened existing Studio copy.");
    } catch (e) { status.textContent = e.message; }
    finally { setBusy(false); }
  });
})();
