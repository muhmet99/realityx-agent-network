# Voice and phone-call architecture

Voice and telephone calling are mandatory REALITYX capabilities.

## Staged implementation
1. Browser speech input/output is a local demo convenience only; browser support and Persian voice quality vary.
2. Local real-time voice: WebRTC + streaming STT/TTS + barge-in. Candidate free/local components: whisper.cpp or faster-whisper for STT and Piper for TTS; benchmark Persian quality and hardware needs before choosing.
3. Local PBX: Asterisk or FreeSWITCH can provide SIP extensions and calls between local SIP clients without buying a public number.
4. Public telephone network: calling ordinary mobile/landline numbers or receiving calls from them requires a carrier route, SIP trunk/provider, SIM/GSM gateway, or equivalent. A virtual DID is one option, not the only option. Localhost alone cannot receive PSTN calls from outside the network.

## Required call flow
PSTN/SIP or WebRTC -> media gateway -> REALITYX voice session -> n8n/API orchestration -> selected scenario and agents -> streamed response -> media gateway.

## Security and consent
Do not expose PBX/SIP ports publicly by default. Use strong SIP credentials, firewall allowlists, TLS/SRTP where supported, and rate limits. Require explicit consent before recording; show recording state and retention controls. Keep provider credentials out of Git and exported workflows. Marketplace agents must not place calls without explicit permission and user confirmation.

## Current implementation boundary
The initial scaffold includes browser speech controls and this telephony design contract only. It does NOT yet place/receive PSTN calls, run a PBX, or implement full-duplex streaming/barge-in. Those are explicit build milestones requiring real endpoint tests.
