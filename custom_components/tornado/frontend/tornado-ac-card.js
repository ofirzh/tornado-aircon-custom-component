/*
 * Tornado AC card — one card per air conditioner with power, mode,
 * temperature, fan, swing, Sleep/Eco and the off timer.
 *
 *   type: custom:tornado-ac-card
 *   entity: climate.tornado_ac_big_ac
 *   name: Big AC                    # optional
 *   timer_presets: [30m, 1h, 2h, 4h] # optional quick timer buttons
 *
 * The off timer select/sensor and the Sleep/Eco switches are found on the
 * same device automatically; timer_entity / timer_end_entity /
 * sleep_entity / eco_entity override the lookup.
 *
 * Served by the Tornado integration; no dashboard resource needed.
 */

const CARD_VERSION = "1.0.0";

const STRINGS = {
  en: {
    off: "Off",
    on: "On",
    current: "Now",
    target: "Target",
    fan: "Fan",
    swing: "Swing",
    vertical: "Swing ↕",
    horizontal: "Swing ↔",
    options: "Options",
    timer: "Off timer",
    timerOff: "No timer",
    timerAt: "Turns off at {time}",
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
    timer: "Таймер выключения",
    timerOff: "Таймер не стоит",
    timerAt: "Выключится в {time}",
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
    timer: "טיימר כיבוי",
    timerOff: "אין טיימר",
    timerAt: "ייכבה ב־{time}",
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
const TEMP_DEBOUNCE_MS = 1200;

// translation_key -> config key, with an entity_id suffix fallback.
const RELATED = {
  timer_entity: { domain: "select", key: "tornado_off_timer", suffix: "_off_timer_duration" },
  timer_end_entity: { domain: "sensor", key: "tornado_off_timer_end", suffix: "_off_timer_status" },
  sleep_entity: { domain: "switch", key: "tornado_sleep_mode", suffix: "_sleep_mode" },
  eco_entity: { domain: "switch", key: "tornado_eco_mode", suffix: "_eco_mode" },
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
    this._config = { timer_presets: DEFAULT_PRESETS, ...config };
    this._signature = null;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const signature = this._stateSignature();
    if (signature !== this._signature) {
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
    // Refresh the "in N min" countdown.
    this._tick = window.setInterval(() => this._render(), 30000);
  }

  disconnectedCallback() {
    window.clearInterval(this._tick);
    window.clearTimeout(this._tempTimer);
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
      ...(sameDay ? {} : { weekday: "short" }),
    });
  }

  // ------------------------------------------------------------------ render

  _render() {
    if (!this._config) return;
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

    const modes = (a.hvac_modes ?? []).filter((m) => m !== "off");
    const modeButtons = modes
      .map(
        (m) => `<button class="seg mode ${m === mode ? "active" : ""}" style="--chip-color:${MODE_COLORS[m] ?? color}"
          data-action="mode" data-value="${escapeHtml(m)}" ${unavailable ? "disabled" : ""}
          title="${escapeHtml(this._t("modes")[m] ?? m)}">
          <ha-icon icon="${MODE_ICONS[m] ?? "mdi:thermostat"}"></ha-icon>
          <span>${escapeHtml(this._t("modes")[m] ?? m)}</span></button>`,
      )
      .join("");

    const fans = (a.fan_modes ?? [])
      .map(
        (f) => `<button class="seg ${f === a.fan_mode ? "active" : ""}"
          data-action="fan" data-value="${escapeHtml(f)}" ${isOn ? "" : "disabled"}>
          ${escapeHtml(this._t("fans")[f] ?? f)}</button>`,
      )
      .join("");

    const swingV = a.swing_mode === "on";
    const swingH = a.swing_horizontal_mode === "on";
    const hasSwingH = a.swing_horizontal_modes !== undefined;

    this.shadowRoot.innerHTML = `${this._styles()}
      <ha-card style="--mode-color:${color}" dir="${dir}"><div class="content">
        <div class="header">
          <div class="title">
            <div class="name">${escapeHtml(name)}</div>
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

        <div class="segments" style="--count:${modes.length}">${modeButtons}</div>

        <div class="section">
          <div class="section-title">${this._t("fan")}</div>
          ${fans ? `<div class="segments" style="--count:${(a.fan_modes ?? []).length}">${fans}</div>` : ""}
          ${this._swingRow(isOn, swingV, swingH, hasSwingH)}
        </div>

        ${this._optionsSection(isOn)}

        ${this._timerSection(unavailable)}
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
    if (!buttons.length) return "";
    return `<div class="section">
        <div class="section-title">${this._t("options")}</div>
        <div class="segments" style="--count:${buttons.length}">${buttons.join("")}</div>
      </div>`;
  }

  _timerSection(unavailable) {
    const selectId = this._related("timer_entity");
    const select = selectId && this._hass.states[selectId];
    if (!select) return "";
    const options = select.attributes.options ?? [];
    const current = select.state;
    const active = current && current !== "off" && current !== "unknown" && current !== "unavailable";

    const endId = this._related("timer_end_entity");
    const endState = endId && this._hass.states[endId];
    const endIso = endState?.state ?? select.attributes.end_time;
    const end = endIso && !["unknown", "unavailable", ""].includes(endIso) ? new Date(endIso) : null;

    let status = this._t("timerOff");
    if (active && end && !Number.isNaN(end.getTime())) {
      status = `${this._t("timerAt", { time: this._formatTime(end) })} · ${this._t("timerIn", {
        left: this._formatLeft(end.getTime() - Date.now()),
      })}`;
    }

    const presets = (this._config.timer_presets ?? DEFAULT_PRESETS).filter((p) => options.includes(p));
    const presetButtons = presets
      .map(
        (p) => `<button class="chip small ${p === current ? "active" : ""}" data-action="timer"
          data-value="${escapeHtml(p)}" ${unavailable ? "disabled" : ""}>${escapeHtml(this._durationLabel(p))}</button>`,
      )
      .join("");
    const others = options
      .filter((o) => o !== "off")
      .map(
        (o) => `<option value="${escapeHtml(o)}" ${o === current && !presets.includes(current) ? "selected" : ""}>${escapeHtml(this._durationLabel(o))}</option>`,
      )
      .join("");

    return `<div class="section timer ${active ? "running" : ""}">
        <div class="section-title"><ha-icon icon="mdi:timer-outline"></ha-icon>${this._t("timer")}</div>
        <div class="timer-status">
          <span>${escapeHtml(status)}</span>
          ${active ? `<button class="link" data-action="timer" data-value="off">${this._t("cancel")}</button>` : ""}
        </div>
        <div class="row chips">
          ${presetButtons}
          <select class="chip small more ${active && !presets.includes(current) ? "active" : ""}" data-action="timer-select" ${unavailable ? "disabled" : ""}>
            <option value="" ${presets.includes(current) || !active ? "selected" : ""} disabled>${this._t("timerMore")}</option>
            ${others}
          </select>
        </div>
      </div>`;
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
      case "mode":
        this._call("climate", "set_hvac_mode", { entity_id, hvac_mode: value });
        break;
      case "fan":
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
      case "temp":
        this._stepTemperature(Number(value));
        break;
      case "timer":
        this._call("select", "select_option", { entity_id: this._related("timer_entity"), option: value });
        break;
      default:
        break;
    }
  }

  _onChange(ev) {
    const el = ev.composedPath()[0];
    if (el?.dataset?.action === "timer-select" && el.value) {
      this._call("select", "select_option", { entity_id: this._related("timer_entity"), option: el.value });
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
      try {
        await this._call("climate", "set_temperature", { entity_id: this._config.entity, temperature });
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
      .name { font-size: 1.15em; font-weight: 500; }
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
    description: "Air conditioner control with the off timer",
    preview: true,
  });
  console.info(`%c TORNADO-AC-CARD %c ${CARD_VERSION} `, "color:#fff;background:#2b9af9", "");
}
