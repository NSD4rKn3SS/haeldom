# Hældom Extended Eldom Integration

A Home Assistant integration for [Eldom](https://eldominvest.com/en/index.html) water heaters and convector heaters, controlled through Eldom's cloud APIs with [pyeldom](https://github.com/qbaware/pyeldom).

Hældom is based on [qbaware/homeassistant-eldom](https://github.com/qbaware/homeassistant-eldom) by Qbaware, used under the MIT License (see [LICENSE](./LICENSE)). It is an independent project: it is not affiliated with or endorsed by Eldom or by the original authors.

The short name is written Hældom; its Home Assistant domain, which has to be plain ASCII, is `haeldom`. Because the domain differs, it can be installed next to the original `eldom` integration. Do not enable both for the same Eldom account at the same time, or every device appears twice.

## What is different from the original

- `Timers` operation mode for flat and smart boilers: a boiler that follows its own timers shows `Timers` instead of `Unknown`, and the mode can be selected.
- Smart boilers show what the Eldom website shows about them:
  - `Heating temperature`: the temperature the timers ask for right now
  - `Timer event`: what the timers do next (`Off`, `Start`, `Stop`, `Delayed start`), with the time as an attribute
  - `Timers`: the number of enabled timers, with every timer (days, begin, end, temperature) and the currently active one as attributes
  - `Fault`: on while the boiler reports a fault, with the faults named in an attribute
  - `Anti-legionella`, `Reduced power` and `Frost protection`: on while the boiler is doing that
  - `Self-learning time left`
- Smart boilers' settings can be changed, as on the Eldom website's Settings page:
  - switches: `Set time automatically`, `Seasonal compensation`
  - selects: `Smart correction` (0, +3, +6), `Smart priority`, `Weekly programmer`, and, disabled until you enable them, `Volume` and `Power of the heating element`
  - times: `Low cost tariff begin` and `Low cost tariff end`
- Smart boilers' timers can be changed with the `haeldom.set_timers` action. It takes the timers in the form the `Timers` sensor shows them:

  ```yaml
  action: haeldom.set_timers
  target:
    entity_id: water_heater.my_boiler
  data:
    timers:
      - days: [mon, tue, wed, thu, fri]
        begin: "15:45"
        end: "20:30"
        temperature: 50
      - days: [sat, sun]
        begin: "10:15"
        end: "12:30"
        temperature: 45
        enabled: false
  ```

  A smart boiler has a fixed number of timers (seven); the ones the list does not reach are switched off. A timer's temperature is 20 to 75 °C, and its begin must be before its end.
- Smart boilers show what the website's Statistic and Diagnostic pages do:
  - `Energy today` and `Energy yesterday`: the energy used on the day, with the energy of each hour as the `hourly` attribute. The boiler is asked for its newest figures every 15 minutes, as the website does when its Statistic page is opened.
  - `Last event`: the newest line of the boiler's event log (power supply turned on or off, anti-legionella, faults), with its time and the log as attributes
- Smart boilers' history is kept in Home Assistant's long-term statistics, where it stays after Eldom's 60 days: `haeldom:energy_<device id>` (kWh by hour, with a running total, usable in the Energy dashboard) and `haeldom:temperature_<device id>` (mean, lowest and highest temperature by hour). The first import takes all 60 days; show them with a statistics graph card.
- Smart boilers' settings and timers can be exported and imported, like the website's Export and Import:

  ```yaml
  action: haeldom.export_settings   # returns the settings and timers
  target:
    entity_id: water_heater.smart_boiler_1234
  data:
    name: before_holiday            # optional: also keeps them as haeldom/before_holiday.json
  ---
  action: haeldom.import_settings
  target:
    entity_id: water_heater.smart_boiler_1234
  data:
    name: before_holiday            # or give `settings` and `timers` as an export lists them
  ```

  The settings an import does not list stay as they are; given timers replace all of the boiler's timers.
- Diagnostics can be downloaded from the integration's page; the account and the device IDs are left out of it.
- Boiler operation modes are named as on the Eldom website (`Heating`, `Smart`, `Selflearning`, `Timers`).
- Translated into the languages the Eldom website has, with its own words: Bulgarian, Czech, Dutch, French, German, Hungarian, Russian, Serbian, Slovak, Spanish and Ukrainian.

## Supported devices

Currently, there's primarely support for devices that are managed by the `My Eldom` app (or the `myeldom.com` website).

Devices that are managed via the `Eldom` app (or the `iot.myeldom.com` website) are in experimental support. Some of the devices under experimentation are flat boilers and convector heaters.

## Features

This integration allows you to control Eldom devices via Home Assistant.

Note that there's only one way to control your Eldom devices - via their Cloud APIs. There's no support for local network control.

### 1. Flat boilers

- Operational mode selection
  - `Electric` (corresponds to "Heating")
  - `Eco` (corresponds to "Smart")
  - `High Demand` (corresponds to "Study")
  - `Timers` (corresponds to "Timers": the boiler follows the timers set in the Eldom app)
  - `Off`
- Set target temperature
- Display current temperature (the average of both chambers)
- Enable `Powerful mode` switch (only works while `Eco` mode is enabled)
- Display sensors
  - Heater is currently on/off
  - Day energy consumption
  - Night energy consumption
  - Saved energy
  - Energy usage reset date
  - Chamber 1 temperature
  - Chamber 2 temperature
- `Reset Energy Usage` button

### 2. Smart boilers

- Operational mode selection
  - `Electric` (corresponds to "Heating")
  - `Eco` (corresponds to "Smart")
  - `High Demand` (corresponds to "Study")
  - `Timers` (corresponds to "Timers": the boiler follows the timers set in the Eldom app)
  - `Off`
- Set target temperature
- Display current temperature
- Enable `Powerful mode` switch (only works while `Eco` mode is enabled)
- Display sensors
  - Heater is currently on/off
  - Day energy consumption
  - Night energy consumption
  - Saved energy
  - Energy usage reset date
- `Reset Energy Usage` button

### 3. Naturela boilers

- Operational mode selection
  - `Electric` (corresponds to "On")
  - `Eco` (corresponds to "Holiday")
  - `Off`
- Set target temperature
- Display current temperature
- Enable `Powerful mode` switch (only works while the boiler is not off)
- Display sensors
  - Heater is currently on/off
  - Day energy consumption
  - Night energy consumption
  - Energy usage reset date
  - Solar collector temperature
  - Boiler intake temperature
  - Tank temperature (top, middle, and bottom zones)
  - Electric heater activation temperature
- `Reset Energy Usage` button

### 4. Convector heaters

- Operational mode selection
  - `Heat`
  - `Off`
- Set target temperature
- Display current temperature

### 5. IoT flat boilers

Devices managed via the `Eldom` app (or the `iot.myeldom.com` website) — see the [experimental support note](#supported-devices) above.

- Operational mode selection
  - `Electric` (corresponds to "Extra safe")
  - `Eco` (corresponds to "Eco")
  - `High Demand` (corresponds to "Smart")
  - `Performance` (corresponds to "Powerful")
  - `Off`
- Display current temperature (no target temperature control yet)
- Display sensors
  - Heater is currently on/off
  - Chamber 1 temperature
  - Chamber 2 temperature

### 6. IoT convector heaters

Devices managed via the `Eldom` app (or the `iot.myeldom.com` website) — see the [experimental support note](#supported-devices) above.

- Operational mode selection
  - `Heat`
  - `Off`
- Set target temperature
- Display current temperature
- Display sensors
  - Day energy consumption
  - Night energy consumption

### Showcase

![Flat boiler detailed view](./docs/flat-boiler-detailed-view-new.png)

![Flat boiler main view](./docs/flat-boiler-main-view-new.png)

## Installation

### HACS

1. Open HACS (the Marketplace), open the menu and select `Custom repositories`.
2. Enter `https://github.com/NSD4rKn3SS/haeldom`, choose the type `Integration` and add it.
3. Search for `Hældom`, download it and restart Home Assistant.
4. Continue with [Usage](#usage).

### Custom components

1. Download or clone the integration to your local machine.
2. Navigate to the `custom_components` directory in your Home Assistant installation directory.
3. Copy the folder `custom_components/haeldom` from the downloaded integration to the Home Assistant `custom_components` directory.
4. Restart Home Assistant.

## Usage

- After installation, go to `Settings > Devices & services > Add integration` and search for `Hældom`.
- Provide an Eldom account `email` and `password` and click `Submit`.

## Custom UI Card

If you find the default card boring, you can try out this custom one.

![image](https://github.com/user-attachments/assets/623fef6c-1c99-4ec2-ae4e-e9db7400e784)

<details>
  <summary>YAML</summary>
  
  ```yaml
  features:
    - type: target-temperature
    - type: water-heater-operation-modes
      operation_modes:
        - "off"
        - eco
        - electric
        - high_demand
        - timers
  type: tile
  entity: water_heater.flat_boiler_edab63cb2b9c
  color: primary
  name: Flat Boiler
  hide_state: false
  show_entity_picture: false
  vertical: true
  state_content:
    - state
    - last-changed
  ```
</details>
