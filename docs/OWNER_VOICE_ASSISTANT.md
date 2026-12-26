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
Purchase or assign an inbound DID/SIP number from a provider that explicitly supports the required Iranian inbound route and can route SIP over TLS with SRTP media to OpenAI's SIP endpoint. Configure the provider's SIP destination as:

`sip:PROJECT_ID@sip.api.openai.com;transport=tls`

Use `sip:PROJECT_ID@sip-eu.api.openai.com;transport=tls` if the project is configured for European data residency and the provider supports that route. The provider must confirm SIP TLS signaling and SRTP media compatibility; a provider's claim of outbound calls to Iran does not prove that it can supply an inbound Iranian number.

Create an OpenAI project webhook subscribed to `live.transport.incoming` and point it to the deployed HTTPS endpoint `https://YOUR_API_HOST/webhooks/openai/voice`. Preserve the raw request body and the three webhook signature headers.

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


## Selected number geography
The owner selected **Isfahan, Iran** as the number's city. Procurement target: a newly allocated local business number with Isfahan area code **031**, preferably an 8-digit Tel-X/SIP trunk. This is a target specification only; no number has been reserved or issued.

### Isfahan commercial office lead
Public directories list the TCI Isfahan Naghsh Jahan Telecommunications Complex at Beheshti Nejad Street, Isfahan, with the commercial/customer affairs contact **031-32242004**. Treat this as a lead to verify before visiting; directory information may change. The TCI national website is https://www.tci.ir. Ask for the regional commercial team handling Tel-X/SIP trunk business provisioning.

### Exact request for Isfahan
«برای سامانه مهدیار درخواست واگذاری یک شماره اختصاصی جدید ۸ رقمی با کد استان اصفهان ۰۳۱، از نوع Tel‑X مبتنی بر SIP Trunk دارم. لطفاً موجودی شماره‌های قابل واگذاری، شرایط مالکیت و مدارک، هزینه نصب و آبونمان، ظرفیت تماس هم‌زمان و امکان تحویل تماس ورودی به SBC ابری با IP ثابت را اعلام کنید. همچنین لطفاً پشتیبانی TLS/SRTP یا اینترکانکت امن، حفظ شماره تماس‌گیرنده در هدرهای SIP و امکان تست پیش از خرید را کتبی تأیید فرمایید.»


### Updated Isfahan office contact cross-check
A separate current business-directory lookup returns **Naghsh Jahan Telecommunication Complex** at Beheshti Nejad Street, Isfahan, and lists **+98 31 3224 2004** as the local contact for the TCI Isfahan Naghsh Jahan office. This differs from an older directory number previously recorded; use 031-3224-2004 as the newer directory lead, but call to verify before travel. The business listing does not prove that this number is the Tel-X sales desk. Ask to be transferred to the commercial/customer affairs unit for business SIP/Tel-X provisioning.
