const SCENE_PRESET_LABELS = Object.freeze({
  "": "Auto / Default",
  "(Auto / None)": "Auto / Default",
  MARIO: "Super Mario",
  TOHO: "Touhou Project",
  MIKU: "Hatsune Miku",
  IA: "Virtual Singer IA",
  GUMI: "GUMI Vocaloid",
  IMAS: "THE iDOLiM@STER",
  IMAS_CG: "iDOLiM@STER Cinderella Girls",
  IMAS_ML: "iDOLiM@STER Million Live",
  IMAS_SIDEM: "iDOLiM@STER SideM",
  LOVELIVE: "Love Live Franchise",
  YOKAI: "Yo-kai Watch",
  YOKAI_MATSURI: "Yo-kai Festival",
  YOKAI_HATSUKOI: "Yo-kai Hatsukoi",
  YOKAI_TOKOROTEN: "Yo-kai Tokoroten",
  YOKAI_YOUGOTA: "Yo-kai Yougota",
  MH3RD: "Monster Hunter Portable 3rd",
  MH3G: "Monster Hunter 3G",
  DQ10: "Dragon Quest X",
  PZD: "Puzzle & Dragons",
  BUTTOBURST: "Buttoburst Battle",
  TONKATSUDJ: "Tonkatsu DJ Agetarou",
  TOUKEN: "Touken Ranbu",
  TT: "Taiko TT",
  YMCK: "YMCK Chiptune",
  I7ID7: "IDOLiSH7 Unit",
  I7NATSU: "IDOLiSH7 Natsu",
  I7REV: "Re:vale Unit",
  I7TRI: "TRIGGER Unit",
  OSHIRI: "Butt Detective",
  GB: "Granblue / GB",
  CLOUDS: "Sky & Clouds",
  __custom__: "Custom",
});

document.querySelectorAll("#scenePresetSelect, #scenePresetInput").forEach((select) => {
  Array.from(select.options).forEach((option) => {
    if (Object.prototype.hasOwnProperty.call(SCENE_PRESET_LABELS, option.value)) {
      option.textContent = SCENE_PRESET_LABELS[option.value];
    }
  });
});
