# Tornado Aircon Custom Component for Home Assistant

## Description

This custom component integrates Tornado Aircon devices with Home Assistant, allowing you to control and monitor your air conditioning units directly from the Home Assistant interface.

## Installation

### Option 1: Manual Installation

1. Download the `custom_components` folder from this repository.
2. Copy the `custom_components/tornado_aircon` directory into your Home Assistant `config/custom_components` directory.
3. Restart Home Assistant.

### Option 2: Installation via HACS

1. Ensure you have [HACS](https://hacs.xyz/) installed in your Home Assistant setup.
2. Navigate to **HACS** → **Integrations**.
3. Click the three dots menu in the top right corner and select **Custom repositories**.
4. Add the repository URL `https://github.com/romfreiman/tornado-aircon-custom-component` and select the category as **Integration**.
5. Find and install the "Tornado Air Conditioner" integration from the HACS store.
6. Restart Home Assistant.

## Configuration

To set up the Tornado Air Conditioner integration in Home Assistant:

1. Navigate to **Settings** → **Devices & Services**
2. Click **Add Integration**
3. Search for "Tornado Air Conditioner"
4. In the configuration screen, enter:
   - Your Tornado app email address
   - Your Tornado app password
   - Region: Select USA (Note: Verified working with Israel-based deployments)
5. Click **Submit** to complete the setup

## Features

- **Climate Control**: Full control of power, mode, temperature, and fan speed
- **Swing Control**: Control vertical and horizontal swing independently
- **Real-time Monitoring**: Current temperature, humidity, and operational status
- **Advanced Timer System**: Set timers with multiple actions (turn off, sleep mode)
- **🆕 CoolDown Mode**: Instant cooling relief with automatic transition to quiet operation
- **Sleep Mode**: Direct control of quiet operation mode
- **Smart Automations**: Perfect integration with Home Assistant automations and scripts

### CoolDown and WarmUp
Cool (CoolDown) or heat (WarmUp) hard for a few minutes, then drop to a quiet fan speed. Both work the same way and have their own settings:
- **One button** - turns the AC on in Cool / Heat mode at the starting fan speed (even if it was off). Starting one ends the other.
- **Then quiet** - after the duration (15, 20 or 30 min) the fan switches to the target speed. Defaults: High for 15 min, then Low; change them in the card (⚙) or the CoolDown / WarmUp select entities. Changes apply to the next CoolDown.
- **Respects your changes** - if power, mode or fan were changed meanwhile (Home Assistant, remote or app), CoolDown ends and leaves the AC as it is. Turning the AC off ends it too.
- **Stop early** - turning the switch off (or `tornado.cancel_cooldown` / `tornado.cancel_warmup`) switches to the target speed right away.
- **Survives restarts, verified** - settings and a running CoolDown/WarmUp are stored; the final fan change is confirmed by the AC and retried, with a notification if it fails.

### Off Timer
Turn the air conditioner off after a chosen time:
- **One control** - pick `15 min`, `30 min` or `1-12 h` in the *Off Timer* select to start, `Off` to cancel. Setting a timer never turns the AC on.
- **Shows when** - the *Off Timer End* sensor holds the turn-off time (Home Assistant displays "in 25 minutes").
- **Survives restarts** - the end time is stored immediately; after a restart the timer resumes, or turns the AC off right away if it expired meanwhile.
- **Verified** - the timer only finishes once the AC reports it is off; otherwise it retries (30 s, 1, 2, 5 min) and then shows a notification.
- **Cancellation** - turning the AC off from Home Assistant cancels the timer; turning it off with the remote or the vendor app does not.

### On Timer
Turn the air conditioner on after a chosen time, in its last mode and temperature:
- **One control** - pick a duration in the *On Timer* select to start, `Off` to cancel; the *On Timer End* sensor holds the turn-on time. It is independent of the off timer, so "on in 1 h, off in 4 h" works.
- **Stays set** - turning the AC on earlier, by any means, does not cancel it. If the AC is already on at that time nothing is sent.
- **Survives restarts** - if Home Assistant was down at the turn-on time, the AC is turned on only when that was at most 15 minutes ago; otherwise you get a notification.
- **Verified** - retried and reported like the off timer. Turning the AC off from Home Assistant during the retries stops them.
- **In the card** - offered while the AC is off, with a confirmation showing the mode and temperature it will resume. A running timer is also shown while the AC is on.

### Dashboard card
The integration ships a **Tornado AC card** (loaded automatically, no resource to add):
power, temperature, mode, fan, swing, Sleep/Eco and the on/off timers in one card.

```yaml
type: custom:tornado-ac-card
entity: climate.tornado_ac_big_ac
# optional:
name: Living room
timer_presets: [30m, 1h, 2h, 4h]   # quick timer buttons; all durations are under "More…"
```

The timer selects/sensors and Sleep/Eco switches are found on the same device; override them with
`timer_entity`, `timer_end_entity`, `on_timer_entity`, `on_timer_end_entity`, `sleep_entity`, `eco_entity` if needed.

## Usage

Once configured, you will see new entities in Home Assistant for each Tornado Aircon unit:

### Core Entities
- **Climate** - main AC control
- **Off Timer** (select) - start/cancel the off timer
- **Off Timer End** (timestamp sensor) - when the off timer turns the AC off
- **On Timer** (select) / **On Timer End** (timestamp sensor) - the same for turning the AC on
- **Sleep Mode / Eco Mode** (switches)
- **CoolDown / WarmUp** (switches) - one-button cooling / heating boost

### Configuration Entities
- **CoolDown Duration / Starting Fan / Target Fan** - `select` entities configuring CoolDown

### Services
- `tornado.set_timer` - start the off timer (`duration`: `15m`, `30m`, `1h` ... `12h`); target any entity or device of the AC
- `tornado.cancel_timer` - cancel the off timer
- `tornado.set_on_timer` / `tornado.cancel_on_timer` - the same for the on timer
- `tornado.start_cooldown` - start CoolDown (optional `duration`, `starting_fan_mode`, `target_fan_mode` override the stored settings)
- `tornado.cancel_cooldown` - stop CoolDown now and switch to the target speed
- `tornado.start_warmup` / `tornado.cancel_warmup` - the same for WarmUp

All entities can be used in automations, scripts, and dashboards for complete smart home integration.

## How it talks to the cloud

The integration uses the AUX Cloud (BroadLink DNA) client vendored from
[maeek/ha-aux-cloud](https://github.com/maeek/ha-aux-cloud) (`custom_components/tornado/aux_cloud/`):

- **Push first**: state changes arrive over the cloud relay websocket and update entities immediately.
- **Commands** go over the websocket (HTTP fallback), are shown in the UI right away, and are rolled back if the cloud rejects them.
- **HTTP scan** runs every 30 minutes to pick up added/removed devices and correct drift; while the websocket is down it runs every 5 minutes.
- **Errors**: rejected credentials open a re-authentication prompt; an unreachable cloud is retried; AUX Cloud outages (HTTP 5xx) show a notification.

## Troubleshooting

If you encounter any issues, please check the Home Assistant logs for error messages. You can also open an issue on the [GitHub repository](https://github.com/romfreiman/tornado-aircon-custom-component/issues).

## Contributing

Contributions are welcome! Please open a pull request with your changes. Make sure to follow the [contributing guidelines](CONTRIBUTING.md).

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

## Resources

- [Home Assistant Documentation](https://www.home-assistant.io/docs/)
- [Home Assistant Community Forum](https://community.home-assistant.io/)
- [HACS Documentation](https://hacs.xyz/docs/)

## Acknowledgements

Special shoutout to [@maeek](https://github.com/maeek) for their great work on [ha-aux-cloud](https://github.com/maeek/ha-aux-cloud) as a baseline for this Home Assistant component. The cloud client in `custom_components/tornado/aux_cloud/` is vendored from ha-aux-cloud v2.0.1 under the MIT License (see [its LICENSE](custom_components/tornado/aux_cloud/LICENSE)).
Also, thanks to [@thewh1teagle](https://github.com/thewh1teagle) for their excellent work on [tornado-control](https://github.com/thewh1teagle/tornado-control) which inspired this component.

## TODO

- Add a custom integration icon.
