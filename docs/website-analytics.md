# Website interaction analytics

The website uses GA4 measurement ID `G-7V30S7M4NZ` from
`website/src/layouts/Base.astro` to send profile interaction events directly
through `gtag.js`. Automatic page views are disabled for this direct tag because
the existing Google Tag Manager container already sends page views. No GTM
Custom Event triggers are needed for the interaction events below.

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

Confirm event receipt in GA4's Realtime or DebugView reports, or in the Events
report after processing. Register parameters such as `assessor_id`,
`record_type`, and `link_type` as event-scoped custom dimensions in GA4 if they
should be available in standard reports. The “Key events” report remains empty
until the events are marked as key events in GA4; it is not the general event
activity report.
