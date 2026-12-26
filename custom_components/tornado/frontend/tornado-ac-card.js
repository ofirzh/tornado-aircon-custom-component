/*
 * Tornado AC card — one card per air conditioner with power, mode,
 * temperature, fan, swing, Sleep/Eco and the on/off timers.
 *
 *   type: custom:tornado-ac-card
 *   entity: climate.tornado_ac_big_ac
 *   name: Big AC                    # optional
 *   timer_presets: [30m, 1h, 2h, 4h] # optional quick timer buttons
 *
 * The timer selects/sensors and the Sleep/Eco switches are found on the same
 * device automatically; timer_entity / timer_end_entity / on_timer_entity /
 * on_timer_end_entity / sleep_entity / eco_entity override the lookup.
 *
 * Served by the Tornado integration; no dashboard resource needed.
 */

const CARD_VERSION = "1.1.0";

const STRINGS = {
  en: {
    off: "Off",
    on: "On",
    current: "Now",
    target: "Target",
    fan: "Fan",
    swing: "Swing",
    vertical: "Swing",
    horizontal: "Swing",
    options: "Options",
    more: "More",
    cooldown: "CoolDown",
    warmup: "WarmUp",
    boostInfo: "{from} → {to} · {min} min",
    boostLeft: "{left} left",
    cdDuration: "Duration",
    cdStart: "Start",
    cdThen: "Then",
    settings: "Settings",
    deviceInfo: "Device info",
    confirmTitle: "Start {boost} on {device}?",
    confirmMode: "Mode",
    confirmFan: "Fan",
    confirmFanPlan: "{from} for {min} min, then {to}",
    confirmTemp: "Target temperature",
    confirmTempKept: "{temp} (unchanged)",
    confirmTurnOn: "The air conditioner will be turned on.",
    confirmStart: "Start",
    dismiss: "Cancel",
    timer: "Off timer",
    timerOff: "No timer",
    timerAt: "Turns off at {time}",
    onTimer: "On timer",
    onTimerAt: "Turns on at {time}",
    onConfirmTitle: "Turn on {device} at {time}?",
    onConfirmNote: "It resumes its last mode. To change it, press Cancel and set the mode first.",
    onConfirmStart: "Confirm",
    timerIn: "in {left}",
    timerMore: "More…",
    cancel: "Cancel",
    sleep: "Sleep",
    eco: "Eco",
    unavailable: "Unavailable",
    notFound: "Entity not found: {entity}",
    min: "min",
    h: "h",
    modes: { cool: "Cool", heat: "Heat", dry: "Dry", fan_only: "Fan", auto: "Auto", off: "Off" },
    fans: { auto: "Auto", low: "Low", medium: "Med", high: "High", turbo: "Turbo", silent: "Silent" },
  },
  ru: {
    off: "Выкл",
    on: "Вкл",
    current: "Сейчас",
    target: "Цель",
    fan: "Вентилятор",
    swing: "Жалюзи",
    vertical: "Вертикально",
    horizontal: "Горизонтально",
    options: "Опции",
    more: "Ещё",
    cooldown: "CoolDown",
    warmup: "WarmUp",
    boostInfo: "{from} → {to} · {min} мин",
    boostLeft: "осталось {left}",
    cdDuration: "Длительность",
    cdStart: "Старт",
    cdThen: "Потом",
    settings: "Настройки",
    deviceInfo: "Об устройстве",
    confirmTitle: "Запустить {boost} для {device}?",
    confirmMode: "Режим",
    confirmFan: "Вентилятор",
    confirmFanPlan: "{from} на {min} мин, потом {to}",
    confirmTemp: "Целевая температура",
    confirmTempKept: "{temp} (не меняется)",
    confirmTurnOn: "Кондиционер будет включён.",
    confirmStart: "Запустить",
    dismiss: "Отмена",
    timer: "Таймер выключения",
    timerOff: "Таймер не стоит",
    timerAt: "Выключится в {time}",
    onTimer: "Таймер включения",
    onTimerAt: "Включится в {time}",
    onConfirmTitle: "Включить {device} в {time}?",
    onConfirmNote: "Включится в последнем режиме. Чтобы изменить его, нажмите «Отмена» и сначала выберите режим.",
    onConfirmStart: "Подтвердить",
    timerIn: "через {left}",
    timerMore: "Ещё…",
    cancel: "Отменить",
    sleep: "Сон",
    eco: "Эко",
    unavailable: "Недоступен",
    notFound: "Сущность не найдена: {entity}",
    min: "мин",
    h: "ч",
    modes: { cool: "Холод", heat: "Тепло", dry: "Сушка", fan_only: "Обдув", auto: "Авто", off: "Выкл" },
    fans: { auto: "Авто", low: "Низк", medium: "Сред", high: "Выс", turbo: "Турбо", silent: "Тихо" },
  },
  he: {
    off: "כבוי",
    on: "פועל",
    current: "עכשיו",
    target: "יעד",
    fan: "מאוורר",
    swing: "תריסים",
    vertical: "אנכי",
    horizontal: "אופקי",
    options: "אפשרויות",
    more: "עוד",
    cooldown: "CoolDown",
    warmup: "WarmUp",
    boostInfo: "{from} ← {to} · {min} דק׳",
    boostLeft: "נותרו {left}",
    cdDuration: "משך",
    cdStart: "התחלה",
    cdThen: "אחר כך",
    settings: "הגדרות",
    deviceInfo: "פרטי מכשיר",
    confirmTitle: "להפעיל {boost} ב{device}?",
    confirmMode: "מצב",
    confirmFan: "מאוורר",
    confirmFanPlan: "{from} למשך {min} דק׳, ואז {to}",
    confirmTemp: "טמפרטורת יעד",
    confirmTempKept: "{temp} (ללא שינוי)",
    confirmTurnOn: "המזגן יידלק.",
    confirmStart: "הפעלה",
    dismiss: "ביטול",
    timer: "טיימר כיבוי",
    timerOff: "אין טיימר",
    timerAt: "ייכבה ב־{time}",
    onTimer: "טיימר הדלקה",
    onTimerAt: "יידלק ב־{time}",
    onConfirmTitle: "להדליק את {device} ב־{time}?",
    onConfirmNote: "המזגן יידלק במצב האחרון. כדי לשנות, לחצו על ביטול ובחרו קודם מצב.",
    onConfirmStart: "אישור",
    timerIn: "בעוד {left}",
    timerMore: "עוד…",
    cancel: "ביטול",
    sleep: "שינה",
    eco: "חסכוני",
    unavailable: "לא זמין",
    notFound: "הישות לא נמצאה: {entity}",
    min: "דק׳",
    h: "ש׳",
    modes: { cool: "קירור", heat: "חימום", dry: "ייבוש", fan_only: "מאוורר", auto: "אוטו", off: "כבוי" },
    fans: { auto: "אוטו", low: "נמוך", medium: "בינוני", high: "גבוה", turbo: "טורבו", silent: "שקט" },
  },
};

const MODE_ICONS = {
  cool: "mdi:snowflake",
  heat: "mdi:fire",
  dry: "mdi:water-percent",
  fan_only: "mdi:fan",
  auto: "mdi:thermostat-auto",
  off: "mdi:power",
};

const MODE_COLORS = {
  cool: "var(--state-climate-cool-color, #2b9af9)",
  heat: "var(--state-climate-heat-color, #ff8100)",
  dry: "var(--state-climate-dry-color, #efbd07)",
  fan_only: "var(--state-climate-fan_only-color, #00bcd4)",
  auto: "var(--state-climate-auto-color, #008000)",
  off: "var(--state-climate-off-color, #8a8a8a)",
};

const DEFAULT_PRESETS = ["30m", "1h", "2h", "4h"];
// Shown directly; the rest of the device's modes go under "More".
const PRIMARY_MODES = ["cool", "heat", "fan_only"];
const PRIMARY_FANS = ["silent", "low", "medium", "high"];
// ac_mark values reported by the CoolDown switch attributes.
const FAN_BY_VALUE = ["auto", "low", "medium", "high", "turbo", "silent"];
// Fan speeds offered in the CoolDown / WarmUp settings panels.
const BOOST_START_FANS = ["medium", "high", "turbo"];
const BOOST_TARGET_FANS = ["silent", "low", "medium"];
// CoolDown and WarmUp share one mechanism; they differ in mode and look.
const BOOSTS = [
  { key: "cooldown", mode: "cool", icon: "mdi:snowflake-alert", color: "var(--state-climate-cool-color, #2b9af9)" },
  { key: "warmup", mode: "heat", icon: "mdi:sun-thermometer", color: "var(--state-climate-heat-color, #ff8100)" },
];
const TIMERS = {
  off: { select: "timer_entity", end: "timer_end_entity", title: "timer", at: "timerAt", icon: "mdi:timer-outline" },
  on: { select: "on_timer_entity", end: "on_timer_end_entity", title: "onTimer", at: "onTimerAt", icon: "mdi:timer-play-outline" },
};
const TEMP_DEBOUNCE_MS = 1200;

// translation_key -> config key, with an entity_id suffix fallback.
const RELATED = {
  timer_entity: { domain: "select", key: "tornado_off_timer", suffix: "_off_timer_duration" },
  timer_end_entity: { domain: "sensor", key: "tornado_off_timer_end", suffix: "_off_timer_status" },
  on_timer_entity: { domain: "select", key: "tornado_on_timer", suffix: "_on_timer" },
  on_timer_end_entity: { domain: "sensor", key: "tornado_on_timer_end", suffix: "_on_timer_end" },
  sleep_entity: { domain: "switch", key: "tornado_sleep_mode", suffix: "_sleep_mode" },
  eco_entity: { domain: "switch", key: "tornado_eco_mode", suffix: "_eco_mode" },
  ...Object.fromEntries(
    ["cooldown", "warmup"].flatMap((b) => [
      [`${b}_entity`, { domain: "switch", key: `tornado_${b}`, suffix: `_${b}` }],
      [`${b}_duration_entity`, { domain: "select", key: `tornado_${b}_duration`, suffix: `_${b}_duration` }],
      [`${b}_start_entity`, { domain: "select", key: `tornado_${b}_starting_fan`, suffix: `_${b}_starting_fan` }],
      [`${b}_target_entity`, { domain: "select", key: `tornado_${b}_target_fan`, suffix: `_${b}_target_fan` }],
    ]),
  ),
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

class TornadoAcCard extends HTMLElement {
  static getStubConfig(hass) {
    const climate = Object.keys(hass?.states ?? {}).find(
      (id) => id.startsWith("climate.") && hass.entities?.[id]?.platform === "tornado",
    );
    return { entity: climate ?? "" };
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { domain: "climate", integration: "tornado" } } },
        { name: "name", selector: { text: {} } },
      ],
    };
  }

  setConfig(config) {
    if (!config?.entity) {
      throw new Error("entity is required (a Tornado climate entity)");
    }
    this._config = {
      timer_presets: DEFAULT_PRESETS,
      modes: PRIMARY_MODES,
      fan_modes: PRIMARY_FANS,
      ...config,
    };
    this._expanded = {};
    this._signature = null;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const signature = this._stateSignature();
    // Re-render when our entities change, and at least once per minute so
    // countdowns ("in N min") stay current while other states update.
    const minute = Math.floor(Date.now() / 60000);
    if (signature !== this._signature || minute !== this._renderedMinute) {
      this._signature = signature;
      this._render();
    }
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  connectedCallback() {
    // Refresh the "in N min" countdown. Mobile apps freeze timers while in
    // the background, so also refresh as soon as the page is shown again.
    this._tick = window.setInterval(() => this._render(), 30000);
    this._onVisible = () => {
      if (document.visibilityState === "visible") this._render();
    };
    document.addEventListener("visibilitychange", this._onVisible);
    window.addEventListener("pageshow", this._onVisible);
    window.addEventListener("focus", this._onVisible);
    this._render();
  }

  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this._onVisible);
    window.removeEventListener("pageshow", this._onVisible);
    window.removeEventListener("focus", this._onVisible);
    window.clearInterval(this._tick);
    window.clearTimeout(this._tempTimer);
    this._closeConfirm();
  }

  // ----------------------------------------------------------------- helpers

  get _lang() {
    const lang = (this._hass?.locale?.language || this._hass?.language || "en").split("-")[0];
    return STRINGS[lang] ? lang : "en";
  }

  _t(key, vars = {}) {
    let text = STRINGS[this._lang][key] ?? STRINGS.en[key] ?? key;
    for (const [name, value] of Object.entries(vars)) {
      text = text.replace(`{${name}}`, value);
    }
    return text;
  }

  _related(configKey) {
    if (this._config[configKey]) return this._config[configKey];
    const spec = RELATED[configKey];
    const entities = this._hass?.entities ?? {};
    const deviceId = entities[this._config.entity]?.device_id;
    if (!deviceId) return undefined;
    const sameDevice = Object.values(entities).filter(
      (e) => e.device_id === deviceId && e.entity_id.startsWith(`${spec.domain}.`),
    );
    return (
      sameDevice.find((e) => e.translation_key === spec.key)?.entity_id ??
      sameDevice.find((e) => e.entity_id.endsWith(spec.suffix))?.entity_id
    );
  }

  _stateSignature() {
    if (!this._hass || !this._config) return null;
    const ids = [this._config.entity, ...Object.keys(RELATED).map((k) => this._related(k))];
    return ids
      .map((id) => {
        const s = id && this._hass.states[id];
        return s ? `${id}:${s.state}:${s.last_updated}` : `${id}:-`;
      })
      .join("|");
  }

  _call(domain, service, data) {
    return this._hass.callService(domain, service, data);
  }

  _durationLabel(option) {
    const m = /^(\d+)(m|h)$/.exec(option);
    if (!m) return option;
    return `${m[1]} ${m[2] === "m" ? this._t("min") : this._t("h")}`;
  }

  _formatLeft(ms) {
    const minutes = Math.max(1, Math.ceil(ms / 60000));
    if (minutes < 60) return `${minutes} ${this._t("min")}`;
    const h = Math.floor(minutes / 60);
    const m = minutes % 60;
    return m ? `${h} ${this._t("h")} ${m} ${this._t("min")}` : `${h} ${this._t("h")}`;
  }

  _formatTime(date) {
    const locale = this._hass?.locale?.language || this._hass?.language || "en";
    const sameDay = date.toDateString() === new Date().toDateString();
    return date.toLocaleString(locale, {
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
      ...(sameDay ? {} : { weekday: "short" }),
    });
  }

  // ------------------------------------------------------------------ render

  _render() {
    if (!this._config) return;
    this._renderedMinute = Math.floor(Date.now() / 60000);
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
      this.shadowRoot.addEventListener("change", (ev) => this._onChange(ev));
    }
    if (!this._hass) return;

    const climate = this._hass.states[this._config.entity];
    if (!climate) {
      this.shadowRoot.innerHTML = `${this._styles()}<ha-card><div class="content warning">${escapeHtml(
        this._t("notFound", { entity: this._config.entity }),
      )}</div></ha-card>`;
      return;
    }

    const a = climate.attributes;
    const unavailable = climate.state === "unavailable";
    const mode = unavailable ? "off" : climate.state;
    const isOn = !unavailable && mode !== "off";
    const color = MODE_COLORS[mode] ?? MODE_COLORS.auto;
    const name = this._config.name ?? a.friendly_name ?? this._config.entity;
    const step = a.target_temp_step ?? 0.5;
    const target = this._pendingTemp ?? a.temperature;
    const unit = this._hass.config?.unit_system?.temperature ?? "°C";
    const dir = this._lang === "he" ? "rtl" : "ltr";

    const modeLabel = (m) => this._t("modes")[m] ?? m;
    const modeGroup = this._pickerGroup({
      kind: "mode",
      all: (a.hvac_modes ?? []).filter((m) => m !== "off"),
      primary: this._config.modes,
      current: mode,
      disabled: unavailable,
      button: (m, extra = "") => `<button class="seg mode ${m === mode ? "active" : ""}"
          style="--chip-color:${MODE_COLORS[m] ?? color}" data-action="mode" data-value="${escapeHtml(m)}"
          ${unavailable ? "disabled" : ""} title="${escapeHtml(modeLabel(m))}">
          <ha-icon icon="${MODE_ICONS[m] ?? "mdi:thermostat"}"></ha-icon>
          <span>${escapeHtml(modeLabel(m))}${extra}</span></button>`,
      moreButton: (cur, open, disabled) => cur
        ? `<button class="seg mode active" style="--chip-color:${MODE_COLORS[cur] ?? color}"
            data-action="more" data-value="mode" ${disabled ? "disabled" : ""}>
            <ha-icon icon="${MODE_ICONS[cur] ?? "mdi:thermostat"}"></ha-icon>
            <span>${escapeHtml(modeLabel(cur))} ${open ? "▴" : "▾"}</span></button>`
        : `<button class="seg mode ${open ? "open" : ""}" data-action="more" data-value="mode" ${disabled ? "disabled" : ""}>
            <ha-icon icon="mdi:dots-horizontal"></ha-icon>
            <span>${this._t("more")} ${open ? "▴" : "▾"}</span></button>`,
    });

    const fanLabel = (f) => this._t("fans")[f] ?? f;
    const fanGroup = this._pickerGroup({
      kind: "fan",
      all: a.fan_modes ?? [],
      primary: this._config.fan_modes,
      current: a.fan_mode,
      disabled: !isOn,
      button: (f) => `<button class="seg ${f === a.fan_mode ? "active" : ""}"
          data-action="fan" data-value="${escapeHtml(f)}" ${isOn ? "" : "disabled"}>
          ${escapeHtml(fanLabel(f))}</button>`,
      moreButton: (cur, open, disabled) => `<button class="seg ${cur ? "active" : open ? "open" : ""}"
          data-action="more" data-value="fan" ${disabled ? "disabled" : ""}>
          ${escapeHtml(cur ? fanLabel(cur) : this._t("more"))} ${open ? "▴" : "▾"}</button>`,
    });

    const swingV = a.swing_mode === "on";
    const swingH = a.swing_horizontal_mode === "on";
    const hasSwingH = a.swing_horizontal_modes !== undefined;

    this.shadowRoot.innerHTML = `${this._styles()}
      <ha-card style="--mode-color:${color}" dir="${dir}"><div class="content">
        <div class="header">
          <div class="title">
            <div class="name">${escapeHtml(name)}<button class="info" data-action="info"
              aria-label="${this._t("deviceInfo")}" title="${this._t("deviceInfo")}">
              <ha-icon icon="mdi:information-outline"></ha-icon></button></div>
            <div class="status">${escapeHtml(
              unavailable ? this._t("unavailable") : this._t("modes")[mode] ?? mode,
            )}${isOn && a.fan_mode ? ` · ${escapeHtml(this._t("fans")[a.fan_mode] ?? a.fan_mode)}` : ""}</div>
          </div>
          <button class="power ${isOn ? "on" : ""}" data-action="power" ${unavailable ? "disabled" : ""}
            aria-label="${isOn ? this._t("off") : this._t("on")}">
            <ha-icon icon="mdi:power"></ha-icon>
          </button>
        </div>

        <div class="temps">
          <div class="current">
            <div class="label">${this._t("current")}</div>
            <div class="value">${a.current_temperature ?? "—"}<span class="unit">${unit}</span></div>
          </div>
          <div class="target ${isOn ? "" : "dim"}">
            <button class="round" data-action="temp" data-value="-1" ${unavailable ? "disabled" : ""}>
              <ha-icon icon="mdi:minus"></ha-icon></button>
            <div>
              <div class="label">${this._t("target")}</div>
              <div class="value big">${target ?? "—"}<span class="unit">${unit}</span></div>
            </div>
            <button class="round" data-action="temp" data-value="1" ${unavailable ? "disabled" : ""}>
              <ha-icon icon="mdi:plus"></ha-icon></button>
          </div>
        </div>

        ${modeGroup}

        <div class="section">
          <div class="section-title">${this._t("fan")}</div>
          ${fanGroup}
          ${this._swingRow(isOn, swingV, swingH, hasSwingH)}
        </div>

        ${this._optionsSection(isOn)}

        ${this._timerSection("on", { unavailable, isOn })}
        ${this._timerSection("off", { unavailable, isOn })}
      </div></ha-card>`;
  }

  _swingRow(isOn, swingV, swingH, hasSwingH) {
    const buttons = [
      `<button class="seg inline ${swingV ? "active" : ""}" data-action="swing_v" ${isOn ? "" : "disabled"}>
        <ha-icon icon="mdi:arrow-up-down"></ha-icon><span>${this._t("vertical")}</span></button>`,
    ];
    if (hasSwingH) {
      buttons.push(`<button class="seg inline ${swingH ? "active" : ""}" data-action="swing_h" ${isOn ? "" : "disabled"}>
        <ha-icon icon="mdi:arrow-left-right"></ha-icon><span>${this._t("horizontal")}</span></button>`);
    }
    return `<div class="segments" style="--count:${buttons.length}">${buttons.join("")}</div>`;
  }

  /*
   * Segmented row of the primary options plus a "More" segment that expands
   * a second row with the rest. When the current value is one of the hidden
   * ones, the "More" segment shows it as active.
   */
  _pickerGroup({ kind, all, primary, current, disabled, button, moreButton }) {
    if (!all.length) return "";
    const shown = primary.filter((v) => all.includes(v));
    const extras = all.filter((v) => !shown.includes(v));
    const open = Boolean(this._expanded[kind]) && extras.length > 0;
    const segments = shown.map((v) => button(v));
    if (extras.length) {
      segments.push(moreButton(extras.includes(current) ? current : null, open, disabled));
    }
    let html = `<div class="segments" style="--count:${segments.length}">${segments.join("")}</div>`;
    if (open) {
      html += `<div class="segments extra" style="--count:${extras.length}">${extras
        .map((v) => button(v))
        .join("")}</div>`;
    }
    return html;
  }

  _optionsSection(isOn) {
    const buttons = [];
    for (const [configKey, label, icon] of [
      ["sleep_entity", "sleep", "mdi:power-sleep"],
      ["eco_entity", "eco", "mdi:leaf"],
    ]) {
      const id = this._related(configKey);
      const state = id && this._hass.states[id];
      if (state) {
        buttons.push(`<button class="seg inline ${state.state === "on" ? "active" : ""}" data-action="toggle"
          data-value="${escapeHtml(id)}" ${isOn ? "" : "disabled"}>
          <ha-icon icon="${icon}"></ha-icon><span>${this._t(label)}</span></button>`);
      }
    }

    const boosts = BOOSTS.map((b) => {
      const id = this._related(`${b.key}_entity`);
      return { ...b, id, state: id && this._hass.states[id] };
    }).filter((b) => b.state);
    const running = boosts.find((b) => b.state.state === "on");
    const open = Boolean(this._expanded.options);
    if (boosts.length) {
      buttons.push(`<button class="seg inline ${running ? "active" : open ? "open" : ""}"
        ${running ? `style="--chip-color:${running.color}"` : ""} data-action="more" data-value="options">
        <ha-icon icon="${running ? running.icon : "mdi:dots-horizontal"}"></ha-icon>
        <span>${running ? this._t(running.key) : `${this._t("more")} ${open ? "▴" : "▾"}`}</span></button>`);
    }
    if (!buttons.length) return "";

    const extra = open ? boosts.map((b) => this._boostRow(b)).join("") : "";
    return `<div class="section">
        <div class="section-title">${this._t("options")}</div>
        <div class="segments" style="--count:${buttons.length}">${buttons.join("")}</div>
        ${extra}
      </div>`;
  }

  _boostRow(boost) {
    const { key, id, state, icon, color } = boost;
    const on = state.state === "on";
    const a = state.attributes;
    const from = this._t("fans")[FAN_BY_VALUE[a.starting_fan_mode]] ?? a.starting_fan_mode;
    const to = this._t("fans")[FAN_BY_VALUE[a.target_fan_mode]] ?? a.target_fan_mode;
    let info = this._t("boostInfo", { from, to, min: a.duration ?? "" });
    const end = a.end_time ? new Date(a.end_time) : null;
    if (on && end && !Number.isNaN(end.getTime())) {
      info = this._t("boostLeft", { left: this._formatLeft(end.getTime() - Date.now()) });
    }
    const settingsKey = `${key}_settings`;
    const settingsOpen = Boolean(this._expanded[settingsKey]);
    return `<div class="segments extra boost" style="--boost-color:${color}">
        <button class="seg inline wide ${on ? "active" : ""}" data-action="boost"
          data-value="${escapeHtml(key)}" ${state.state === "unavailable" ? "disabled" : ""}>
          <ha-icon icon="${icon}"></ha-icon><span>${this._t(key)}</span>
          <span class="hint">${escapeHtml(info)}</span></button>
        <button class="seg ${settingsOpen ? "open" : ""}" data-action="more" data-value="${settingsKey}"
          aria-label="${this._t("settings")}" title="${this._t("settings")}">
          <ha-icon icon="mdi:cog"></ha-icon></button>
      </div>
      ${settingsOpen ? this._boostSettings(key, color) : ""}`;
  }

  _boostSettings(key, color) {
    const row = (configKey, label, shown, format) => {
      const id = this._related(configKey);
      const select = id && this._hass.states[id];
      if (!select) return "";
      const options = select.attributes.options ?? [];
      const values = (shown ?? options).filter((o) => options.includes(o));
      if (!values.includes(select.state) && options.includes(select.state)) values.push(select.state);
      const chips = values
        .map(
          (o) => `<button class="chip small ${o === select.state ? "active" : ""}" data-action="select"
            data-entity="${escapeHtml(id)}" data-value="${escapeHtml(o)}">${escapeHtml(format(o))}</button>`,
        )
        .join("");
      return `<div class="setting"><span class="setting-label">${label}</span><div class="row chips">${chips}</div></div>`;
    };
    const fan = (f) => this._t("fans")[f] ?? f;
    const minutes = (o) => {
      const m = /^(\d+)min$/.exec(o);
      return m ? `${m[1]} ${this._t("min")}` : o;
    };
    return `<div class="settings-panel" style="--boost-color:${color}">
        ${row(`${key}_duration_entity`, this._t("cdDuration"), null, minutes)}
        ${row(`${key}_start_entity`, this._t("cdStart"), BOOST_START_FANS, fan)}
        ${row(`${key}_target_entity`, this._t("cdThen"), BOOST_TARGET_FANS, fan)}
      </div>`;
  }

  /*
   * Off timer or on timer section. While a timer runs only its status and
   * Cancel are shown; the choices come back once it is cancelled or has fired.
   * A running on timer stays visible while the AC is on, so it isn't forgotten.
   */
  _timerSection(kind, { unavailable, isOn }) {
    const timer = TIMERS[kind];
    const selectId = this._related(timer.select);
    const select = selectId && this._hass.states[selectId];
    if (!select) return "";
    const options = select.attributes.options ?? [];
    const current = select.state;
    const active = current && current !== "off" && current !== "unknown" && current !== "unavailable";
    if (kind === "on" && isOn && !active) return "";

    const endId = this._related(timer.end);
    const endState = endId && this._hass.states[endId];
    const endIso = endState?.state ?? select.attributes.end_time;
    const end = endIso && !["unknown", "unavailable", ""].includes(endIso) ? new Date(endIso) : null;

    let status = this._t("timerOff");
    if (active && end && !Number.isNaN(end.getTime())) {
      status = `${this._t(timer.at, { time: this._formatTime(end) })} · ${this._t("timerIn", {
        left: this._formatLeft(end.getTime() - Date.now()),
      })}`;
    }
    // What the AC will resume; while it is on, its mode is shown above anyway.
    const resume = kind === "on" && active && !isOn && !unavailable ? this._resumeState() : null;
    const resumeHtml = resume?.mode
      ? `<div class="resume" style="color:${resume.color}"><ha-icon icon="${resume.icon}"></ha-icon>
          ${escapeHtml([resume.label, resume.temp].filter(Boolean).join(" · "))}</div>`
      : "";

    let choices = "";
    if (!active) {
      const presets = (this._config.timer_presets ?? DEFAULT_PRESETS).filter((p) => options.includes(p));
      const presetButtons = presets
        .map(
          (p) => `<button class="chip small" data-action="timer" data-kind="${kind}" data-value="${escapeHtml(p)}"
            ${unavailable ? "disabled" : ""}>${escapeHtml(this._durationLabel(p))}</button>`,
        )
        .join("");
      const others = options
        .filter((o) => o !== "off")
        .map((o) => `<option value="${escapeHtml(o)}">${escapeHtml(this._durationLabel(o))}</option>`)
        .join("");
      choices = `<div class="row chips">
          ${presetButtons}
          <select class="chip small more" data-action="timer-select" data-kind="${kind}" ${unavailable ? "disabled" : ""}>
            <option value="" selected disabled>${this._t("timerMore")}</option>
            ${others}
          </select>
        </div>`;
    }

    return `<div class="section timer ${active ? "running" : ""}">
        <div class="section-title"><ha-icon icon="${timer.icon}"></ha-icon>${this._t(timer.title)}</div>
        <div class="timer-status">
          <span>${escapeHtml(status)}</span>
          ${active ? `<button class="link" data-action="timer" data-kind="${kind}" data-value="off">${this._t("cancel")}</button>` : ""}
        </div>
        ${resumeHtml}
        ${choices}
      </div>`;
  }

  /* Mode and temperature the AC resumes when it is only powered on. */
  _resumeState() {
    const climate = this._hass.states[this._config.entity];
    const a = climate?.attributes ?? {};
    const mode = climate && !["off", "unavailable", "unknown"].includes(climate.state) ? climate.state : a.last_hvac_mode;
    const temp = this._pendingTemp ?? a.temperature;
    const unit = this._hass.config?.unit_system?.temperature ?? "°C";
    return {
      mode,
      label: mode ? this._t("modes")[mode] ?? mode : "—",
      // The target temperature has no effect in fan-only mode.
      // The isolate marks keep "24 °C" in order in right-to-left text.
      temp: mode === "fan_only" || temp === undefined || temp === null ? "" : `\u2066${temp} ${unit}\u2069`,
      icon: MODE_ICONS[mode] ?? "mdi:air-conditioner",
      color: MODE_COLORS[mode] ?? MODE_COLORS.off,
    };
  }

  _setTimer(kind, option) {
    if (kind === "on" && option !== "off") {
      this._openOnTimerConfirm(option);
      return;
    }
    this._call("select", "select_option", { entity_id: this._related(TIMERS[kind].select), option });
  }

  // ------------------------------------------------------------- navigation

  _openDeviceInfo() {
    const entityId = this._config.entity;
    const deviceId = this._hass.entities?.[entityId]?.device_id;
    if (deviceId && this._hass.user?.is_admin) {
      // Same navigation the HA frontend uses for its own links.
      window.history.pushState(null, "", `/config/devices/device/${deviceId}`);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
      return;
    }
    // Non-admins cannot open device pages: show the climate dialog instead.
    this.dispatchEvent(
      new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }),
    );
  }

  // ----------------------------------------------------------- confirmation

  _openConfirm(boost, switchId) {
    const climate = this._hass.states[this._config.entity];
    const a = this._hass.states[switchId].attributes;
    const fans = this._t("fans");
    const device = this._config.name ?? climate?.attributes.friendly_name ?? this._config.entity;
    const unit = this._hass.config?.unit_system?.temperature ?? "°C";
    const temp = climate?.attributes.temperature;
    const turnsOn = !climate || climate.state === "off";
    const rows = [
      [this._t("confirmMode"), this._t("modes")[boost.mode] ?? boost.mode],
      [
        this._t("confirmFan"),
        this._t("confirmFanPlan", {
          from: fans[FAN_BY_VALUE[a.starting_fan_mode]] ?? a.starting_fan_mode,
          to: fans[FAN_BY_VALUE[a.target_fan_mode]] ?? a.target_fan_mode,
          min: a.duration ?? "",
        }),
      ],
    ];
    if (temp !== undefined && temp !== null) {
      rows.push([this._t("confirmTemp"), this._t("confirmTempKept", { temp: `${temp} ${unit}` })]);
    }

    this._showDialog({
      icon: boost.icon,
      color: boost.color,
      title: this._t("confirmTitle", { boost: this._t(boost.key), device }),
      body: `<dl>${rows.map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd>`).join("")}</dl>
          ${turnsOn ? `<p class="note">${escapeHtml(this._t("confirmTurnOn"))}</p>` : ""}`,
      startLabel: this._t("confirmStart"),
      onStart: () => this._call("switch", "turn_on", { entity_id: switchId }),
    });
  }

  _openOnTimerConfirm(option) {
    const m = /^(\d+)(m|h)$/.exec(option);
    const selectId = this._related("on_timer_entity");
    if (!m || !selectId) return;
    const at = new Date(Date.now() + Number(m[1]) * (m[2] === "h" ? 3600000 : 60000));
    const climate = this._hass.states[this._config.entity];
    const device = this._config.name ?? climate?.attributes.friendly_name ?? this._config.entity;
    const resume = this._resumeState();
    this._showDialog({
      icon: resume.icon,
      color: resume.color,
      filled: true,
      darkText: resume.mode === "dry", // white is unreadable on yellow
      title: this._t("onConfirmTitle", { device, time: this._formatTime(at) }),
      body: `<div class="resume">${escapeHtml([resume.label, resume.temp].filter(Boolean).join(" · "))}</div>
          <div class="in">${escapeHtml(this._t("timerIn", { left: this._durationLabel(option) }))}</div>
          <p class="note">${escapeHtml(this._t("onConfirmNote"))}</p>`,
      startLabel: this._t("onConfirmStart"),
      onStart: () => this._call("select", "select_option", { entity_id: selectId, option }),
    });
  }

  /* Modal with Cancel / start; "filled" paints the whole dialog in its color. */
  _showDialog({ icon, color, filled = false, darkText = false, title, body, startLabel, onStart }) {
    this._closeConfirm();
    const onColor = darkText ? "#212121" : "#fff";
    const host = document.createElement("div");
    host.setAttribute("data-tornado-confirm", "");
    const root = host.attachShadow({ mode: "open" });
    root.innerHTML = `<style>
        .backdrop {
          position: fixed; inset: 0; z-index: 9999; display: grid; place-items: center;
          background: rgba(0, 0, 0, .45); padding: 16px; box-sizing: border-box;
          font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif);
        }
        .dialog {
          width: min(380px, 100%); box-sizing: border-box; padding: 20px;
          background: var(--card-background-color, #fff); color: var(--primary-text-color, #212121);
          border-radius: var(--ha-dialog-border-radius, 24px);
          box-shadow: 0 8px 32px rgba(0, 0, 0, .3);
        }
        .title { display: flex; align-items: center; gap: 10px; font-size: 1.15em; font-weight: 500; }
        .title ha-icon { color: ${color}; --mdc-icon-size: 26px; flex: none; }
        dl { display: grid; grid-template-columns: auto 1fr; gap: 8px 16px; margin: 18px 0 0; }
        dt { color: var(--secondary-text-color, #727272); }
        dd { margin: 0; }
        .note { margin: 14px 0 0; color: var(--secondary-text-color, #727272); }
        .actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 22px; }
        button {
          font: inherit; cursor: pointer; border-radius: 20px; padding: 9px 18px;
          border: 1px solid var(--divider-color, #ddd); background: none; color: inherit;
        }
        button.start { background: ${color}; border-color: ${color}; color: #fff; font-weight: 500; }
        .resume { font-size: 1.7em; font-weight: 500; margin-top: 18px; }
        .in { margin-top: 2px; }
        .filled { background: ${color}; color: ${onColor}; }
        .filled .title ha-icon { color: inherit; --mdc-icon-size: 36px; }
        .filled .note { color: inherit; opacity: .9; }
        .filled button { border-color: currentColor; }
        .filled button.start { background: #fff; border-color: #fff; color: #212121; }
      </style>
      <div class="backdrop" data-act="dismiss">
        <div class="dialog ${filled ? "filled" : ""}" role="dialog" aria-modal="true" dir="${this._lang === "he" ? "rtl" : "ltr"}">
          <div class="title"><ha-icon icon="${icon}"></ha-icon>
            <span>${escapeHtml(title)}</span></div>
          ${body}
          <div class="actions">
            <button data-act="dismiss">${escapeHtml(this._t("dismiss"))}</button>
            <button class="start" data-act="start">${escapeHtml(startLabel)}</button>
          </div>
        </div>
      </div>`;
    root.addEventListener("click", (ev) => {
      const act = ev.composedPath().find((el) => el.dataset?.act)?.dataset.act;
      // Clicks inside the dialog body bubble to the backdrop: only react to
      // the buttons or to a click on the backdrop itself.
      if (act === "start") {
        this._closeConfirm();
        onStart();
      } else if (act === "dismiss" && (ev.target.dataset?.act === "dismiss")) {
        this._closeConfirm();
      }
    });
    this._onConfirmKey = (ev) => {
      if (ev.key === "Escape") this._closeConfirm();
    };
    window.addEventListener("keydown", this._onConfirmKey);
    document.body.appendChild(host);
    this._confirmHost = host;
    root.querySelector("button.start").focus();
  }

  _closeConfirm() {
    if (this._onConfirmKey) window.removeEventListener("keydown", this._onConfirmKey);
    this._onConfirmKey = undefined;
    this._confirmHost?.remove();
    this._confirmHost = undefined;
  }

  // ------------------------------------------------------------------ events

  _onClick(ev) {
    const button = ev.composedPath().find((el) => el.dataset?.action && el.tagName === "BUTTON");
    if (!button || button.disabled) return;
    const { action, value } = button.dataset;
    const entity_id = this._config.entity;
    const a = this._hass.states[entity_id]?.attributes ?? {};
    switch (action) {
      case "power": {
        const isOn = this._hass.states[entity_id].state !== "off";
        this._call("climate", isOn ? "turn_off" : "turn_on", { entity_id });
        break;
      }
      case "more":
        this._expanded[value] = !this._expanded[value];
        this._render();
        break;
      case "mode":
        this._expanded.mode = false;
        // Re-pressing the current mode or speed would only make the AC beep.
        if (value === this._hass.states[entity_id].state) {
          this._render();
          break;
        }
        this._call("climate", "set_hvac_mode", { entity_id, hvac_mode: value });
        break;
      case "fan":
        this._expanded.fan = false;
        if (value === a.fan_mode) {
          this._render();
          break;
        }
        this._call("climate", "set_fan_mode", { entity_id, fan_mode: value });
        break;
      case "swing_v":
        this._call("climate", "set_swing_mode", {
          entity_id,
          swing_mode: a.swing_mode === "on" ? "off" : "on",
        });
        break;
      case "swing_h":
        this._call("climate", "set_swing_horizontal_mode", {
          entity_id,
          swing_horizontal_mode: a.swing_horizontal_mode === "on" ? "off" : "on",
        });
        break;
      case "toggle":
        this._call("switch", "toggle", { entity_id: value });
        break;
      case "boost": {
        const boost = BOOSTS.find((b) => b.key === value);
        const id = this._related(`${value}_entity`);
        if (!boost || !id) break;
        if (this._hass.states[id]?.state === "on") {
          // Stopping is safe (drops to the target speed): no confirmation.
          this._call("switch", "turn_off", { entity_id: id });
        } else {
          this._openConfirm(boost, id);
        }
        break;
      }
      case "info":
        this._openDeviceInfo();
        break;
      case "temp":
        this._stepTemperature(Number(value));
        break;
      case "timer":
        this._setTimer(button.dataset.kind, value);
        break;
      case "select":
        this._call("select", "select_option", { entity_id: button.dataset.entity, option: value });
        break;
      default:
        break;
    }
  }

  _onChange(ev) {
    const el = ev.composedPath()[0];
    if (el?.dataset?.action === "timer-select" && el.value) {
      const { value } = el;
      el.value = ""; // back to "More…" in case the confirmation is dismissed
      this._setTimer(el.dataset.kind, value);
    }
  }

  _stepTemperature(direction) {
    const a = this._hass.states[this._config.entity].attributes;
    const step = a.target_temp_step ?? 0.5;
    const base = this._pendingTemp ?? a.temperature ?? a.min_temp ?? 24;
    const next = Math.min(a.max_temp ?? 32, Math.max(a.min_temp ?? 16, base + direction * step));
    this._pendingTemp = Math.round(next / step) * step;
    this._render();
    window.clearTimeout(this._tempTimer);
    this._tempTimer = window.setTimeout(async () => {
      const temperature = this._pendingTemp;
      const current = this._hass.states[this._config.entity]?.attributes.temperature;
      try {
        // Back where it started (or clamped at the limit): nothing to send.
        if (temperature !== undefined && temperature !== current) {
          await this._call("climate", "set_temperature", { entity_id: this._config.entity, temperature });
        }
      } finally {
        this._pendingTemp = undefined;
        this._render();
      }
    }, TEMP_DEBOUNCE_MS);
  }

  // ------------------------------------------------------------------ styles

  _styles() {
    return `<style>
      :host { display: block; }
      ha-card { overflow: hidden; }
      .content { padding: 16px; display: flex; flex-direction: column; gap: 16px; }
      .warning { color: var(--error-color, #db4437); }
      button { font: inherit; color: inherit; }
      .header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
      .name { font-size: 1.15em; font-weight: 500; display: flex; align-items: center; gap: 8px; }
      .info {
        border: none; background: none; cursor: pointer; padding: 4px; margin: -4px 0; line-height: 0;
        color: var(--secondary-text-color); border-radius: 50%;
      }
      .info ha-icon { --mdc-icon-size: 18px; }
      .status { color: var(--secondary-text-color); font-size: 0.9em; margin-top: 2px; }
      .power {
        width: 44px; height: 44px; border-radius: 50%; border: none; cursor: pointer; flex: none;
        background: var(--secondary-background-color, #eee); color: var(--secondary-text-color);
        display: grid; place-items: center; transition: background .2s, color .2s;
      }
      .power.on { background: var(--mode-color); color: #fff; }
      .temps { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
      .label { color: var(--secondary-text-color); font-size: 0.8em; text-transform: uppercase; letter-spacing: .04em; }
      .value { font-size: 1.6em; font-weight: 400; }
      .value.big { font-size: 2.4em; color: var(--mode-color); line-height: 1.1; }
      .unit { font-size: 0.5em; margin-inline-start: 2px; vertical-align: super; }
      .target { display: flex; align-items: center; gap: 12px; text-align: center; }
      .target.dim .value.big { color: var(--secondary-text-color); }
      .round {
        width: 40px; height: 40px; border-radius: 50%; cursor: pointer;
        border: 1px solid var(--divider-color, #ddd); background: none; display: grid; place-items: center;
      }
      .row { display: flex; flex-wrap: wrap; gap: 8px; }
      .segments {
        display: grid; grid-template-columns: repeat(var(--count), minmax(0, 1fr));
        border: 1px solid var(--divider-color, #ddd); border-radius: 12px; overflow: hidden;
      }
      .seg {
        border: none; background: none; cursor: pointer; padding: 8px 2px; min-width: 0;
        display: flex; flex-direction: column; align-items: center; gap: 2px;
        font-size: 0.82em; color: var(--primary-text-color); --chip-color: var(--mode-color);
        border-inline-start: 1px solid var(--divider-color, #ddd); transition: background .15s, color .15s;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
      }
      .seg:first-child { border-inline-start: none; }
      .seg.mode { padding: 10px 2px 8px; }
      .seg.inline { flex-direction: row; justify-content: center; gap: 6px; padding: 8px 6px; }
      .seg.inline ha-icon { --mdc-icon-size: 18px; }
      .seg.open { background: var(--secondary-background-color, #eee); }
      .segments.extra { margin-top: -2px; }
      .seg.wide { justify-content: flex-start; padding: 10px 12px; }
      .seg .hint { margin-inline-start: auto; color: inherit; opacity: .75; font-size: 0.95em; }
      .segments.boost { grid-template-columns: minmax(0, 1fr) 48px; }
      .segments.boost .seg, .settings-panel .chip { --chip-color: var(--boost-color); }
      .settings-panel {
        display: flex; flex-direction: column; gap: 10px; padding: 12px;
        border: 1px solid var(--divider-color, #ddd); border-radius: 12px;
      }
      .setting { display: flex; flex-direction: column; gap: 6px; }
      .setting-label { color: var(--secondary-text-color); font-size: 0.85em; }

      .seg span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
      .seg ha-icon { --mdc-icon-size: 22px; }
      .seg.active { background: var(--chip-color); color: #fff; }
      .seg:disabled { opacity: .45; cursor: default; }
      .chip {
        display: inline-flex; align-items: center; gap: 6px; cursor: pointer;
        padding: 8px 12px; border-radius: 18px; border: 1px solid var(--divider-color, #ddd);
        background: none; font-size: 0.95em; --chip-color: var(--mode-color);
        transition: background .15s, color .15s, border-color .15s;
      }
      .chip.small { padding: 6px 10px; font-size: 0.88em; }
      .chip ha-icon { --mdc-icon-size: 18px; }
      .chip.active { background: var(--chip-color); border-color: var(--chip-color); color: #fff; }
      .chip:disabled, .round:disabled, .power:disabled { opacity: .45; cursor: default; }
      select.chip { appearance: none; -webkit-appearance: none; color: var(--primary-text-color); background: none; }
      select.chip option { color: initial; }
      .section { display: flex; flex-direction: column; gap: 8px; }
      .section-title {
        display: flex; align-items: center; gap: 6px;
        color: var(--secondary-text-color); font-size: 0.85em; font-weight: 500;
      }
      .section-title ha-icon { --mdc-icon-size: 18px; }
      .timer { border-top: 1px solid var(--divider-color, #ddd); padding-top: 12px; }
      .timer-status { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 24px; }
      .timer.running .timer-status span { color: var(--primary-color); font-weight: 500; }
      .timer .resume { display: flex; align-items: center; gap: 6px; font-weight: 500; }
      .timer .resume ha-icon { --mdc-icon-size: 18px; }
      .timer .chip { --chip-color: var(--primary-color); }
      .link {
        border: none; background: none; cursor: pointer; padding: 4px 0;
        color: var(--primary-color); font-weight: 500;
      }
    </style>`;
  }
}

if (!customElements.get("tornado-ac-card")) {
  customElements.define("tornado-ac-card", TornadoAcCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "tornado-ac-card",
    name: "Tornado AC",
    description: "Air conditioner control with on and off timers",
    preview: true,
  });
  console.info(`%c TORNADO-AC-CARD %c ${CARD_VERSION} `, "color:#fff;background:#2b9af9", "");
}
