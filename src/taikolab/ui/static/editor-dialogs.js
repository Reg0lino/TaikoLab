// Both creation and customization use the same accessible, in-page decision card.
function labDialog(title, message, choices = [["ok","OK","btn-accent"]], configure = null) {
  return new Promise(resolve => {
    const previous = document.activeElement;
    const backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop lab-overlay";
    const card = document.createElement("section");
    card.className = "modal-card";
    card.setAttribute("role","dialog");
    card.setAttribute("aria-modal","true");
    card.setAttribute("aria-label",title);
    const heading = document.createElement("strong");
    heading.textContent = title;
    const body = document.createElement("div");
    body.className = "lab-message";
    body.textContent = message;
    const controls = document.createElement("div");
    controls.className = "modal-actions";
    card.append(heading,body);
    const read = configure?.(card);
    card.append(controls);
    backdrop.append(card);
    const siblings = Array.from(document.body.children).filter(el => !el.inert);
    siblings.forEach(el => el.inert = true);
    document.body.append(backdrop);
    function finish(key) {
      const result = read && key !== "cancel" ? read(key) : key;
      if (result === undefined) return;
      backdrop.remove();
      siblings.forEach(el => el.inert = false);
      previous?.focus({preventScroll:true});
      resolve(result);
    }
    for (const [key,label,cls] of choices) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.className = cls || "";
      button.onclick = () => finish(key);
      controls.append(button);
    }
    backdrop.onkeydown = event => {
      event.stopPropagation();
      if (event.key === "Escape") {event.preventDefault(); finish("cancel");}
      if (event.key === "Tab") {
        const focusable = [...card.querySelectorAll("input:not(:disabled),button:not(:disabled),select:not(:disabled)")];
        const next = (focusable.indexOf(document.activeElement)+(event.shiftKey?-1:1)+focusable.length)%focusable.length;
        event.preventDefault();
        focusable[next].focus();
      }
    };
    card.querySelector("input[type=text],button")?.focus();
  });
}
const labNotice = message => labDialog("TaikoLab",String(message));
async function labConfirm(title, message, label="Continue") {
  return await labDialog(title,message,[["cancel","Cancel"],["accept",label,"btn-warn"]]) === "accept";
}
async function labProfileName() {
  const answer = await labDialog("Save slider profile","Enter a name for these settings.",
    [["cancel","Cancel"],["save","Save profile","btn-accent"]], card => {
      const field = document.createElement("input");
      field.type="text";
      field.placeholder="Profile name";
      field.setAttribute("aria-label","Profile name");
      card.append(field);
      field.onkeydown = e => {if (e.key==="Enter") card.querySelector(".btn-accent").click();};
      return () => field.value.trim() ? {name:field.value.trim()} : undefined;
    });
  return answer?.name;
}
