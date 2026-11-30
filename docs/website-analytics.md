# Website interaction analytics

The website bootstraps its Google Tag Manager container from
`website/src/layouts/Base.astro`, including the required `gtm.js` startup event.
Profile interactions push custom events to `window.dataLayer`; Google Analytics
receives them only when the GTM container has GA4 event tags configured for the
event names below.

| Event | Trigger | Parameters |
| --- | --- | --- |
| `endorsement_open` | A visitor opens an endorsement drawer | `assessor_id`, `record_type`, `evidence_band`, `has_video` |
| `evidence_link_click` | A visitor follows a source or supporting evidence link | `assessor_id`, `record_type`, `link_type`, `link_host` |
| `youtube_video_play` | An embedded YouTube recording starts or resumes | `assessor_id`, `record_type` |
| `youtube_video_complete` | An embedded YouTube recording ends | `assessor_id`, `record_type` |

The events intentionally omit the person's name, profile slug, record title,
and full destination URL. `link_host` contains only the destination hostname.
YouTube play and completion events are observed through the YouTube IFrame API;
the API script is loaded only when a visitor opens a record containing a video.

To report these in GA4, create a GTM Custom Event trigger for each event name
and connect it to a GA4 Event tag. Register parameters such as `assessor_id`,
`record_type`, and `link_type` as event-scoped custom dimensions in GA4 if they
should be available in standard reports. First confirm event receipt in GA4's
Realtime or DebugView reports. The “Key events” report remains empty until the
events are marked as key events in GA4; it is not the general event activity
report. A `dataLayer` event appearing in the browser does not by itself confirm
that the GTM container is forwarding it to the intended GA4 property.
