# DeepAlpha: alternate news discovery and source independence

DeepAlpha keeps candidate links separate from cited evidence. A candidate does
not show that a story is accurate, that its event matches the contract, or
that it was published at GDELT's first-seen timestamp. Candidate leads never
enter the forecaster or count toward its confidence. A user can explicitly
open the prefilled discovery link when normal search yields too few
independent sources or is unavailable.

The optional server-side DOC lookup is off unless
`VELIA_DEEPALPHA_GDELT_LOOKUP=1`. Verify that the fixed public GDELT host
returns expected JSON from the intended deployment network before enabling.
The adapter uses the public endpoint documented by
[The GDELT Project](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/).
The [GDELT Project](https://www.gdeltproject.org/) is credited alongside
discovery links in the UI. This lightweight HTTP implementation does not
vendor the MIT Python client or pull in its Pandas stack. No publisher
article body is collected. Follow upstream attribution and each publisher's
terms separately.

When enabled, one process allows at most one lookup every 30 seconds with a
4-second total timeout, a three-minute wait after a 429/503, no redirects,
retries, or permanent query storage. Only normalized public words from
the question are sent. Do not submit personal information. No extra model
request is made. Disable lookup if the gateway cannot reliably reach GDELT.

Source deduplication applies to both current DeepAlpha modes. Multiple
outlets with substantial overlapping passages, or linked by an explicit
shared wire credit and similar writing, do not count as independent
confirmation. Numeric disagreements and negation changes are kept for
review. This is not a universal detector of paraphrases or common upstream
claims.
