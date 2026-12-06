# Ashly Pema for Home Assistant

Control Ashly Pema amplifiers (Protea ne series) from Home Assistant: mutes, levels, temperatures and the DSP matrix. It talks to each amp directly over the network, using Ashly's own protocol (UDP port 3100), so no cloud service and no Protea software is needed.

## What you get, per amp

- **8 mute switches**, one per output channel, named from the channel names in Protea (for example *Ch 1 Main Hall Front mute*). The switch is **on when the channel is muted**.
- **Mute all** and **Unmute all** buttons.
- **8 level faders** (0 to -40 dB), one per output. These set the amp's remote (software) attenuator, the same control as the Remote knob in Protea. Polarity and link settings are kept.
- **8 temperature sensors**, one per channel, in °C.
- **Matrix switches (optional):** one switch per input → output route, 64 in all. Turn them on under **Configure** once the amp's DSP mixer is in use. A switch is **on when that input is routed** to that output. Turning one on sets the crosspoint to 0 dB if it was off, and unmutes it. Turning it off mutes the crosspoint and leaves its level alone. The current level shows as an attribute.
- Changes made anywhere else, such as in Protea, show up in Home Assistant within a few seconds.

Add the integration once for each amp.

## Install

**Through HACS (recommended)**

1. In HACS, open the three-dot menu, choose **Custom repositories**, and add `https://github.com/mullahomes2012/ha-ashly-pema` as an **Integration**.
2. Install **Ashly Pema**, then restart Home Assistant.

**By hand**

Copy the `custom_components/ashly_pema` folder into `/config/custom_components/` (the File editor or Samba add-on works), then restart Home Assistant.

## Set up an amp

Go to **Settings → Devices & services → Add integration → Ashly Pema** and fill in:

| Field | What to enter |
| --- | --- |
| IP address | The amp's IP address. Give each amp a fixed address or a DHCP reservation. |
| Name | Optional, for example *Amp 1*. If left blank, the name set in Protea is used. |
| MAC address | Leave blank and Home Assistant will look it up. If it can't (for example if the amp is on another subnet), copy it from Protea's **Network Properties** tab. |
| User name / Password | The **admin** login from Protea's **Security** tab. The *default* user is View Only, so changes made with it are refused. |

Under **Configure** you can change how often Home Assistant checks the amp (5 seconds by default) and turn the matrix switches on or off.

To change an amp's IP address or password later, open the amp's **⋮** menu and choose **Reconfigure**. Leave the password blank to keep the saved one. If the amp starts refusing the saved password, Home Assistant asks for a new one under **Settings → Repairs / Devices & services**.

## Notes

- Only the **output** mutes are controlled; input mutes are left alone.
- Matrix routes only work where the route exists in the DSP. If a line was deleted in Protea's DSP tab, its switch will have no effect; leave the lines in place and use the switches instead.
- Ashly's protocol limits passwords to 8 characters.
- If Home Assistant says the amp didn't answer, check that the IP and MAC addresses are right, and that nothing between Home Assistant and the amp blocks UDP port 3100.
- If changes are refused, check the user name and password.

## Troubleshooting log

Add this to `configuration.yaml`, restart Home Assistant, and the details will appear in **Settings → System → Logs**:

```yaml
logger:
  logs:
    custom_components.ashly_pema: debug
```
