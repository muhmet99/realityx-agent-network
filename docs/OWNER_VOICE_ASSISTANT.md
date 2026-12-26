# MAHDYAR owner-only phone assistant

## Intended behavior
- The owner calls a dedicated telephone number using the phone's normal dialer.
- The mobile app does not need to be open or installed on the calling phone.
- Staff accounts do not use this telephone entry point.
- Incoming calls are accepted only when the SIP `From` number exactly matches `VOICE_OWNER_ALLOWLIST`.
- Caller ID can be spoofed. Allowlisting is only a first gate, not strong identity proof.
- Financial, staff, branch, announcement, and other administrative tools are deliberately NOT exposed by the current voice gateway. A separate spoken/PIN verification flow, authorization checks, confirmation prompts, and audit records must be completed before those tools are enabled.

## Current implementation status
The backend has an inbound OpenAI GPT-Live webhook at `POST /webhooks/openai/voice`. It verifies the webhook signature and timestamp, deduplicates deliveries in the database, checks the owner caller allowlist, rejects other callers, and accepts an allowed call with Persian instructions.

This is an integration scaffold, not an activated public phone service. No phone number is assigned, no SIP trunk is connected, and no live call has been tested. The initial voice session is conversational only; it must not claim to read live MAHDYAR data or execute administrative actions.

## Required hosting secrets
Set these in the backend host's Secret Manager, never in Git:
- `OPENAI_API_KEY`: server-side API key for the project with GPT-Live SIP enabled.
- `OPENAI_WEBHOOK_SECRET`: signing secret for the OpenAI webhook subscribed to `live.transport.incoming`.
- `VOICE_OWNER_ALLOWLIST`: comma-separated exact E.164 number(s) belonging to the owner, e.g. `+98912...`.
- Optional `OPENAI_LIVE_MODEL` (defaults to `gpt-live-1.1`) and `OPENAI_LIVE_VOICE` (defaults to `marin`).

## Phone provider and routing

**Selected procurement route: Telobal Belgian fixed DID (not yet purchased).** The current public Belgium listing shows standard geographic/national DID options with free setup and a published monthly price of USD 4.99; the final Iranian-toman checkout amount, number inventory, and eligibility must be confirmed in the logged-in order flow before payment. Telobal's Persian FAQ states that incoming calls can be routed to SIP equipment and that Shetab/card-to-card-network payment is supported. Public SIP notes currently document UDP signaling on port 5060 and G.711 A-law/U-law; they do not prove direct TLS/SRTP compatibility with OpenAI.

Provider references:
- Belgium inventory: https://www.telobal.com/phone-numbers/belgium
- Persian FAQ and SIP routing/payment details: https://www.telobal.com/fa/faq
- Number selection and ordering: https://www.telobal.com/fa/phone-numbers

**Required topology:** ordinary PSTN caller -> Belgian Telobal DID -> Telobal SIP delivery -> controlled MAHDYAR SBC -> OpenAI Live SIP endpoint. Do not configure Telobal to send directly to OpenAI until Telobal confirms TLS signaling and SRTP media support. The SBC must terminate the provider's supported SIP/media leg and originate a separately secured TLS/SRTP leg to OpenAI. Do not forward the call to a mobile/PSTN number; this adds per-minute charges and bypasses the intended SIP integration.

OpenAI SIP destination on the secured SBC-to-OpenAI leg:
`sip:PROJECT_ID@sip.api.openai.com;transport=tls`

Use `sip:PROJECT_ID@sip-eu.api.openai.com;transport=tls` only if the OpenAI project is configured for European data residency and that endpoint is selected deliberately. The backend webhook remains:
`https://YOUR_API_HOST/webhooks/openai/voice`
Subscribe the OpenAI project webhook to `live.transport.incoming`, preserve the raw request body and signature headers, and configure the voice gateway secrets in the host's Secret Manager.

### Telobal order and technical acceptance checklist
1. Select a Belgian geographic fixed DID (not the +32-48 SMS-capable mobile product and not toll-free) from the current inventory.
2. Before payment, verify the final payable amount is displayed in toman and the checkout uses an Iranian bank/Shetab gateway. Do not proceed if checkout requires USD or a foreign card.
3. Ask Telobal to confirm in writing that the exact DID accepts ordinary inbound voice calls from the owner's actual carrier and that inbound PSTN calls can be routed to a customer-controlled SIP SBC.
4. Confirm caller-ID preservation in SIP `From` and/or `P-Asserted-Identity`, DTMF RFC2833, G.711 codec, channel count, inbound minute charges, renewal/cancellation rules, and any Belgian end-user/address/document requirements.
5. Ask for the SIP delivery mode, source IPs, authentication method, and whether SIP over UDP/RTP is the only supported customer-facing transport. The public FAQ currently lists UDP port 5060 and RTP media ranges; do not assume TLS/SRTP is available on this leg.
6. Only after the provider confirms the route, configure a controlled SBC to bridge the Telobal leg to OpenAI using TLS/SRTP. Firewall the SBC to the provider's published signaling/media ranges and OpenAI's required endpoints; do not expose an unauthenticated SIP listener to the public internet.
7. Test a real call from the owner's normal phone dialer, verify the correct E.164 caller identity reaches the webhook, verify non-allowlisted callers are rejected, and measure audio in both directions before enabling any business tools.

The owner allowlist `VOICE_OWNER_ALLOWLIST` must contain the owner's calling number(s), not the Belgian destination DID. Caller ID can be spoofed, so allowlisting is only a first gate. Do not expose private business data or mutating tools until a second factor (PIN/strong verification), role authorization, explicit spoken confirmation, and audit logging are implemented.

## Go-live checklist
1. Choose an Iranian DID or an existing SIP/PBX number with inbound routing.
2. Confirm TLS/SRTP compatibility and the provider's terms/number ownership requirements.
3. Deploy the backend over HTTPS and set the secrets above in the host's secret manager.
4. Configure the OpenAI webhook and provider SIP trunk.
5. Test from the owner's actual phone; test rejection from a non-allowlisted phone.
6. Implement and test a second authentication factor before connecting private branch/financial data or any mutating tools.
7. Implement one audited voice tool at a time, with explicit spoken confirmation for sensitive actions.


## Number selection policy (updated 2026-12-26)
The owner has removed the Isfahan/031 restriction and accepts **any country, city, prefix, and number length**. Select the first legitimate inbound DID/telephone number that:
- can be dialed from the owner's ordinary mobile/landline dialer and carrier;
- delivers inbound calls to a SIP endpoint or a provider-supported secure SBC bridge;
- preserves the original caller number in E.164 format;
- supports the media/signaling requirements needed for the OpenAI Live SIP connection, directly or through a controlled SBC.

The destination DID is a provider-side routing setting; it is not hardcoded in the Android app or the owner allowlist. VOICE_OWNER_ALLOWLIST is the owner's calling number(s), not the number being dialed. Never confuse the two.

### Candidate provider screening (not yet purchased or approved)
- **PBX.IM** advertises Iranian DID/SIP trunk service, self-service routing, and TLS/SRTP, with claims of numbers in Tehran, Isfahan and Mashhad. This is a promising lead only: obtain written confirmation of an actual allocatable DID, inbound SIP delivery method, number reachability from the owner's carrier, caller-ID preservation, and cloud SBC/OpenAI interoperability before paying. Public product page: https://www.pbx.im/services/sip-trunking-provider/ir
- **Hottelecom** advertises +98 virtual numbers, a SIP account after number connection, and forwarding inbound calls to SIP; its page mentions two incoming channels by default. This is another lead, not a verified end-to-end integration. Confirm current number inventory, legal/registration requirements, SIP transport/media security, and dialability from the owner's carrier. Public product page: https://hottelecom.biz/virtual-number-of-iran.html
- **Hivoox** advertises Iran SIP lines/trunks and compatible DID numbers purchased through its own service. Verify that a specific inbound DID can be purchased and that the number is reachable from the owner's carrier; its published trunk details alone do not prove compatibility with OpenAI SIP. Public product pages: https://hivoox.com/shop/voip-line-iran-sip-account and https://hivoox.com/shop/trunk-sip-iran-voip-1002
- **Plivo** currently lists Iran outbound PSTN calling but no inbound number types for Iran; it is not a source for an Iranian inbound DID based on its published coverage. Source: https://www.plivo.com/sip-trunking/coverage/ir/

### Required questions before purchase
1. What exact number will be assigned, in what country, and can the owner's current mobile carrier dial it?
2. Can inbound PSTN calls be delivered to a customer-controlled SIP endpoint or cloud SBC?
3. Is the original caller number preserved in E.164 in SIP From/P-Asserted-Identity?
4. Are SIP TLS and SRTP supported end-to-end, or can a controlled SBC securely bridge the provider to OpenAI?
5. Are DTMF, G.711 A-law/µ-law, concurrent channels, and inbound pricing documented?
6. What identity documents, registration rules, setup fees, monthly fees, and cancellation terms apply?

### Go/no-go rule
Do not pay until the provider confirms in writing that the exact DID is allocated, reachable from the owner's phone carrier, and supports inbound SIP routing. Prefer a reversible trial/test DID. The first successful call must be tested from the owner's ordinary phone dialer. Never place SIP passwords or API secrets in Git or chat; enter them only in the provider portal and backend Secret Manager.
## Verified provider findings (checked 2026-12-26)
- Iran-first candidate: Telecommunication Company of Iran (TCI) Tel-X / SIP trunk. TCI's regional official channel describes an 8-digit SIP-based Tel-X number supporting multiple simultaneous inbound/outbound calls; it lists connection to the TCI network and suitable telephone equipment as prerequisites, with sales through regional commercial offices and 2010. This establishes that a domestic SIP service exists, but does not establish TLS/SRTP, public-cloud reachability, caller-ID header behavior, or eligibility for this specific customer. Treat it as the first provider to qualify, not as already compatible. Source: https://t.me/s/mazandarantelecomp (Tel-X post).
- DIDWW's Iran page explicitly shows Local SIP Trunking as **Not available** and International A-Z termination as **Available**. The latter is call termination, not proof of an inbound +98 DID. Source: https://www.didww.com/voice/global-sip-trunking/Iran.
- didlogic documents TLS on port 5061 and SRTP for inbound calls subject to confirmation with support, but its public page does not confirm Iranian inbound DID inventory. Do not treat it as an approved +98 number source until written confirmation. Source: https://didlogic.com/faq/.

### First procurement action
Contact TCI commercial support at 2010 or the relevant provincial commercial office and request a new Tel-X 8-digit number plus SIP trunk. Ask them to answer the provider-screening questions above in writing, especially whether the trunk can be delivered to a customer-controlled cloud SBC over an agreed secure/private interconnect, and whether caller ID is preserved. If the TCI network access prerequisite means the service is only reachable inside its private network, ask for the supported enterprise interconnect option; do not assume a public Internet SIP endpoint exists.

Suggested Persian request:
«برای سامانه پاسخ‌گوی هوشمند تلفنی سازمانی، درخواست واگذاری یک شماره اختصاصی ۸ رقمی Tel‑X به‌همراه SIP Trunk ورودی دارم. لطفاً اعلام فرمایید آیا امکان تحویل تماس‌های ورودی به IP ثابت یا SBC ابری اختصاصی وجود دارد؟ آیا SIP TLS و SRTP پشتیبانی می‌شود یا امکان ارتباط امن از طریق شبکه اختصاصی/اینترکانکت وجود دارد؟ آیا شماره واقعی تماس‌گیرنده در هدرهای SIP مانند From و P‑Asserted‑Identity حفظ می‌شود؟ پیش‌نیاز اتصال به شبکه مخابرات، مدارک، هزینه نصب و آبونمان، ظرفیت تماس هم‌زمان و زمان واگذاری چیست؟ لطفاً پاسخ فنی و پیش‌فاکتور ارائه فرمایید.»


### Numberland screening (2026-12-26)
The owner is willing to use any country, prefix, or number length, provided the owner can dial it from an ordinary phone keypad. Numberland (https://numberland.ir/) was reviewed. Public descriptions focus on virtual numbers for online-service verification/SMS, including ordinary, rental, and permanent numbers. No verifiable public evidence was found that a Numberland number supports inbound PSTN voice calls, SIP registration/trunk delivery, call forwarding to a customer-controlled SIP endpoint, or TLS/SRTP. Therefore do not purchase any Numberland number for the MAHDYAR voice assistant unless Numberland support confirms all of the following in writing: (1) inbound voice calls from ordinary mobile/fixed phones, (2) exact country and dialable E.164 number, (3) SIP URI/trunk or reliable forwarding to a customer-controlled SIP SBC, (4) caller ID preservation, (5) TLS/SRTP or an explicitly documented secure interconnect, (6) monthly/activation/minute costs and cancellation/refund terms. A number advertised only for SMS/OTP is not suitable. Support contact published by Numberland: https://nmbr.ir/support .

Owner's phone origin/country is not yet confirmed, so do not select a country or assume international dialing costs. Prefer the lowest total-cost voice-capable DID that the owner can dial from their handset, not the lowest-cost SMS-only virtual number.


### DID Logic evaluation (2026-12-26)
DID Logic (https://didlogic.com/) publicly documents inbound virtual DIDs in 140+ countries, SIP delivery to PBX/AI voice systems, a REST API for SIP trunk provisioning/CDRs/reports, and TLS/SRTP options. Published headline pricing starts at USD 2/month for local numbers and USD 0.01/min inbound, but actual country/number prices vary. Its Promo tier is advertised as free for 30 days with one number allocation and API access; after 30 days new users are automatically moved to Core, whose minimum monthly commitment is USD 20. Do not treat the promotional period as a permanent free plan; review downgrade/cancellation and billing terms before activating. Sources: https://didlogic.com/virtual-phone-numbers/ ; https://didlogic.com/pricing/phone-numbers/ ; https://didlogic.com/account-levels/ ; https://didlogic.com/voice/sip-trunks/sip-trunking/ .

Important qualification: DID Logic's public pricing page lists many countries but does not establish a specific available number for this owner or prove it is reachable from the owner's actual SIM. The owner's originating SIM country remains unconfirmed. Create an account only if comfortable with identity verification and the automatic plan transition; first check the portal's live inventory and total recurring commitment. Ask sales to confirm the exact DID country/number, caller reachability from the owner's carrier, inbound SIP destination format, caller-ID preservation, TLS/SRTP path to the OpenAI SIP edge, and any restrictions for AI/automated calls. Their terms also state that inbound SIP URI calls from public internet/external companies to a DID Logic gateway URI are not supported; this is distinct from purchasing a DID and routing its inbound PSTN calls outward to the customer's SIP endpoint. Confirm the latter flow in writing before payment. Terms: https://didlogic.com/terms-and-conditions/ .

API note: a provider REST API is not itself a phone number and is not required for the initial inbound-call path. The essential purchase is a voice-capable DID with supported inbound SIP routing. The MAHDYAR backend can later use a provider API for provisioning/usage automation if the chosen account tier exposes the required endpoints and credentials. Do not place provider API keys or SIP passwords in the repository.

### Numberland vs voice DID decision
No public Numberland API or product documentation was found that proves inbound PSTN voice plus SIP routing. Do not buy an SMS/OTP virtual number there for this use case. If the owner already purchased a Numberland product, verify its exact product type and refund/expiry conditions with support; it may be unrelated to a voice DID. For lowest-risk testing, prefer a reversible voice-DID trial with a provider that confirms the exact route and total post-trial charges in writing. The selected number must be dialable from the owner's real handset; do not infer the SIM country from the user's current network location.


### Owner purchasing constraint and Numberland customer reference (2026-12-26)
The owner requires payment in Iranian rials (IRR) and reports that a friend has had a good experience buying from Numberland. Treat this as a positive customer reference for Numberland as a seller, not as proof that every Numberland virtual-number product supports live inbound voice or SIP. Numberland's public-facing channel markets virtual numbers, international SIMs, and premium accounts, but no public API specification or verifiable inbound voice/SIP product documentation was located in this review. The main website could not be inspected by the web retrieval service. Do not dismiss the vendor; request the exact product name/number country and written confirmation from its support. Prefer a Numberland product if it offers real inbound voice and SIP routing and accepts IRR payment.

The procurement priority is now: (1) vendor accepts Iranian rial payment through a legitimate checkout/invoice, (2) exact number is callable from the owner's actual mobile carrier, (3) it receives two-way PSTN voice, (4) inbound call can be routed to a customer-controlled SIP endpoint/SBC or securely bridged, (5) caller ID is preserved, (6) monthly rental, per-minute inbound charge, activation, taxes, and refund terms are clear. A seller's good reputation or a successful SMS-number purchase does not establish voice/SIP capability.

Ask Numberland support for: exact product SKU/name; country and full E.164 number; whether a normal mobile caller can call it and the account can answer live voice; SIP URI/registration/trunk or call-forwarding to a customer's SIP server; API documentation and authentication if API is offered; caller-ID preservation; TLS/SRTP or secure SBC compatibility; all prices payable in IRR; and cancellation/refund policy. If the friend has the same voice-capable product, ask for its exact product page or a redacted screenshot of the product description (hide phone number, order ID, account credentials, and personal details).

Foreign providers such as DID Logic may advertise low USD list prices, but they do not meet the owner's IRR-only payment preference unless a lawful IRR payment channel is explicitly supported. Do not recommend a foreign USD checkout as the primary purchase path. A provider API is optional for the first inbound-call proof of concept; a real voice DID and working SIP route are mandatory.


### IRR-only provider comparison and Google Voice warning (2026-12-26)
The owner explicitly requires all purchases to be payable in Iranian toman via Iranian bank checkout. Do not recommend USD-only checkout as the purchase path.

- **Telobal** (https://www.telobal.com/fa/) is currently the strongest documented candidate found for the MAHDYAR inbound voice use case with Iranian-card payment. Its official FAQ says its numbers are SIP-based, can route incoming calls to SIP equipment, supports call forwarding to SIP, custom SIP devices, caller ID, call events, and cloud PBX routing. Its site says online payment via Shetab. Published sample pricing for a Belgian national DID is USD 4.99 setup + USD 4.99 monthly (shown as toman equivalent on site); Germany local numbers are shown at USD 4.99 setup + USD 9.99 monthly (toman equivalent shown). Prices vary by country and are dollar-denominated even though the site displays toman equivalent and offers Iranian bank payment. Confirm exact current payable toman amount and the specific number's inbound SIP route before ordering. Sources: https://www.telobal.com/fa/faq ; https://www.telobal.com/fa/phone-numbers/belgium/national_%2832-78%29 ; https://www.telobal.com/fa/phone-numbers/germany .
- **Google Voice via Numberland**: Numberland's own public Telegram content mentions Google Voice as a number that supports calls, and a public user guide describes calls via the Google Voice app/web and free incoming calls. However, Google's official support says forwarding calls from a Google Voice number to an automated system is unsupported. Google Voice therefore is NOT a valid direct PSTN-to-MAHDYAR AI bot route unless a supported enterprise SIP Link/Carrier Link arrangement is separately obtained; a consumer Google Voice number bought from a reseller must not be assumed to provide SIP routing. Do not buy it for the MAHDYAR bot. Sources: https://t.me/s/numberland_shop?before=837 ; https://support.google.com/voice/answer/165221?co=EN-US&hl=en .
- **Numberiy** advertises Google Voice OTP activation from 109,500 toman, but its own page describes one-time activation/verification, not a permanent inbound PSTN DID. Do not buy that product for the bot. Source: https://numberiy.com/virtual-number/google-voice .
- **PBX.IM Iran** advertises virtual Iranian numbers and SIP/voice features, but a toman/Shaparak payment path was not verified. Do not select it under the IRR-only requirement until the provider confirms Iranian bank payment and actual number availability. Source: https://www.pbx.im/services/virtual-phone-numbers/ir .

Recommended next purchase path: open a free Telobal account, check live inventory for the lowest monthly DID whose coverage can be called from the owner's actual mobile carrier, then ask sales to confirm in writing (a) payment and invoices in toman via Shetab, (b) inbound SIP registration or customer SIP URI delivery to the MAHDYAR SBC, (c) TLS/SRTP or secure SBC compatibility with OpenAI SIP, (d) caller ID preservation, (e) all activation, monthly, and inbound minute fees. Telobal's published FAQ lists a sample international transfer rate of USD 0.25/min to Iran, rounded up by minute; do not enable PSTN call forwarding to a mobile without checking costs. Prefer direct SIP routing, not PSTN forwarding. No number has been purchased or assigned yet.
