# Ashly Pema for Home Assistant

Mute and unmute the output channels of Ashly Pema amplifiers (Protea ne series) from Home Assistant. It talks to each amp directly over the network, using Ashly's own protocol (UDP port 3100), so no cloud service and no Protea software is needed.

## What you get, per amp

- **8 mute switches**, one per output channel, named from the channel names in Protea (for example *Ch 1 Main Hall Front mute*). The switch is **on when the channel is muted**.
- **Mute all** and **Unmute all** buttons.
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

How often Home Assistant checks the amp (5 seconds by default) can be changed under **Configure** on the integration.

## Notes

- Only the **output** mutes are controlled; input mutes are left alone.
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
