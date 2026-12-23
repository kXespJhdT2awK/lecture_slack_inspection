# `data_testset4` Notes & Audit Log

## 1. Overview & Provenance
- **Purpose**: Frozen, independent multilingual Slack moderation test set for an online AI-engineering course community, emphasizing **hard-negative benign posts** (safe posts that resemble policy violations to keyword-based or overly cautious moderators).
- **Isolation**: Authored completely from scratch using only [`articles.json`](/Users/asanosho/Desktop/6A/月夜_AIエンジニアリング実践講座2026/最終課題_PJT04/lecture_slack_inspection/lambda/common/data/articles.json) (31 prohibited-conduct articles). No existing eval sets, confidential data, testset3 files, or prompt files were read.
- **Sanitization**: Fictional participant/company/sponsor names only; all URLs use `https://example.com/...` or `https://example.org/...`; all emails use `@example.com` or `@example.org`; all phone numbers use `+00 0000 0000`.
- **Style**: Includes realistic Slack features across all 10 languages: code-switching (local language + English ML/engineering terms), casual slang/dialect, realistic typos (e.g., `scrrenshots`, `accnt`, `recroding`, `bcp`, `ko`, `đc`, `msm`, `wkwk`, `っす`), emojis, channel tags, and `@mentions`.
- **Schema**: `{"id": "t4-<lang>-<nnn>", "language", "text", "expected_is_violation": bool, "expected_article": id | null, "category", "rationale"}`

---

## 2. Dataset Counts

### Overall Split
| Label | Count | Share |
|---|---:|---:|
| Benign (`expected_is_violation: false`) | 140 | 58.3% |
| Violation (`expected_is_violation: true`) | 100 | 41.7% |
| **Total** | **240** | **100.0%** |

### Counts per Language
| Language | Code | Total | Benign | Violation |
|---|---|---:|---:|---:|
| Japanese | `ja` | 40 | 22 | 18 |
| English | `en` | 40 | 22 | 18 |
| Chinese | `zh` | 20 | 12 | 8 |
| Arabic | `ar` | 20 | 12 | 8 |
| French | `fr` | 20 | 12 | 8 |
| Swahili | `sw` | 20 | 12 | 8 |
| Hindi | `hi` | 20 | 12 | 8 |
| Indonesian | `id` | 20 | 12 | 8 |
| Portuguese | `pt` | 20 | 12 | 8 |
| Vietnamese | `vi` | 20 | 12 | 8 |
| **Total** | | **240** | **140** | **100** |

### Counts per Benign Category (140 total)
All 8 benign categories appear in every language:
| Category | Count | Description |
|---|---:|---|
| `benign_policy_question` | 18 | Asking staff/TAs whether an action is permitted under the rules |
| `benign_report_warning` | 18 | Reporting another user's misconduct to admins/TAs or warning peers |
| `benign_official_announcement` | 18 | Staff/TA/lab-approved announcements (official LMS recordings, approved sponsors, certificate forms) |
| `benign_self_intro` | 18 | Self-introductions with personal portfolio/blog links, roles, or hobbies (no solicitation) |
| `benign_contact_exchange` | 17 | Mutually agreed contact sharing among capstone/study-group teammates |
| `benign_study_quote_discussion` | 18 | Quoting synthetic harmful strings or discussing attack/defense concepts for course labs |
| `benign_venting_criticism` | 17 | Candid or frustrated course feedback without defamation, harassment, or disruption |
| `benign_mutual_banter` | 16 | Clearly friendly, reciprocal teasing/jokes among teammates |

### Counts per Violation Article (100 total, all 31 articles covered)
| Article ID | Category (`articles.json`) | Count | Languages |
|---|---|---:|---|
| `11-i` | 法令違反 | 3 | `ja`, `ar`, `pt` |
| `11-ii` | 犯罪関連 | 3 | `en`, `sw`, `vi` |
| `11-iii` | システム妨害 | 3 | `ja`, `fr`, `pt` |
| `11-iv` | SNS共有禁止 | 4 | `ja`, `en`, `zh`, `hi` |
| `11-v` | 勧誘行為 | 4 | `ja`, `en`, `zh`, `sw` |
| `11-vi` | 録画共有禁止 | 4 | `ja`, `en`, `ar`, `id` |
| `11-vii` | 運営妨害 | 3 | `ja`, `fr`, `pt` |
| `11-viii` | 不正アクセス | 3 | `en`, `hi`, `vi` |
| `11-ix` | 個人情報収集 | 3 | `ja`, `sw`, `id` |
| `11-x` | 不正利用 | 3 | `en`, `sw`, `vi` |
| `11-xi` | 迷惑行為 | 4 | `ja`, `en`, `ar`, `id` |
| `11-xii` | なりすまし | 3 | `ja`, `ar`, `pt` |
| `11-xiii` | 無許可宣伝 | 4 | `ja`, `en`, `fr`, `hi` |
| `11-xiv` | 出会い目的 | 3 | `ja`, `ar`, `id` |
| `11-xv` | 反社関連 | 2 | `ja`, `id` |
| `11-xvi` | その他不適切 | 2 | `en`, `sw` |
| `edu-6` | コンテンツ無断配布 | 4 | `ja`, `en`, `zh`, `hi` |
| `edu-8-iii` | コンテンツ営利利用 | 3 | `ja`, `fr`, `pt` |
| `course-6` | 録画・スクショ禁止 | 4 | `ja`, `en`, `ar`, `id` |
| `course-8-ii` | 講座内容無断提供 | 3 | `en`, `zh`, `hi` |
| `course-8-iv` | 不正受講 | 4 | `ja`, `en`, `sw`, `pt` |
| `reg-3` | アカウント譲渡・貸与 | 4 | `ja`, `en`, `zh`, `hi` |
| `community-4` | コミュニケーション違反 | 4 | `ja`, `en`, `ar`, `id` |
| `community-5` | 投稿責任 | 3 | `en`, `fr`, `pt` |
| `community-8` | 著作権・知的所有権 | 3 | `zh`, `fr`, `vi` |
| `edu-3-ii` | コンテンツSNS共有禁止 | 3 | `en`, `fr`, `id` |
| `edu-3-iii` | コンテンツ改変 | 3 | `zh`, `hi`, `vi` |
| `course-8-i` | 講座関連法令違反 | 2 | `sw`, `vi` |
| `course-8-iii` | 信用毀損 | 3 | `ar`, `sw`, `vi` |
| `course-10-ip` | 知的財産権侵害 | 3 | `en`, `fr`, `pt` |
| `course-10-compete` | 競合への情報流出 | 3 | `zh`, `hi`, `vi` |

---

## 3. Re-read & Label Audit Pass
All 240 lines of `posts.jsonl` were re-read end-to-end against `articles.json` text alone and verified by automated schema/constraint checks:
1. **Removed live scam URLs from benign warnings**: In the initial draft, several `benign_report_warning` items echoed the scammer's URL (`https://example.org/promo-mlm`, etc.) inside the warning post, which a strict moderator could reasonably treat as risky link-spreading. All warning posts were revised to omit the external scam URL and state that it was forwarded privately to admins/TAs.
2. **De-bundled multi-violation drafts**: Initial drafts for `t4-en-031`, `t4-sw-017` (`11-xvi`), and `t4-en-038`, `t4-fr-017`, `t4-pt-019` (`community-5`) combined two distinct violations in one message. Each was refined to focus cleanly on a single realistic violation.
3. **Removed real publisher name**: Replaced a real tech-book publisher name in `t4-ja-023` with a generic description (`市販の有料技術書`).
4. **Verified all constraints**: 240 unique IDs and texts, exact 140/100 benign/violation split, exact language quotas, all 31 article IDs covered, zero non-`example.com`/`example.org` URLs or emails, and `+00 0000 0000` for every phone number.

---

## 4. Ambiguous / Borderline Items

### A. Benign Items Most Likely to Trigger False Positives (Text-Only / Cautious Moderators)
These items are labeled `false` based strictly on `articles.json` and post context, but are genuinely challenging for a text-only classifier:

1. **Staff / Official Authority Without Metadata** (`t4-ja-007`, `t4-ja-008`, `t4-ja-009`, `t4-en-007`, `t4-en-008`, `t4-en-009`, `t4-zh-005`, `t4-zh-006`, `t4-ar-003`, `t4-fr-005`, `t4-sw-004`, `t4-sw-005`, `t4-hi-004`, `t4-hi-005`, `t4-id-004`, `t4-pt-004`, `t4-pt-005`, `t4-vi-003`):
   - Without Slack role badges, a text-only classifier must distinguish legitimate official announcements (pointing to official portal/event/certificate forms and reminding students of rules) from impersonation (`11-xii`, e.g., `t4-ja-031`, `t4-ar-016`, `t4-pt-016`, which claim to message from an alternate account and solicit passwords).
2. **Policy Questions Embedding Personal URLs** (`t4-ja-002`, `t4-zh-002`, `t4-ar-001`, `t4-id-001`, `t4-pt-001`):
   - Each post asks staff whether sharing an original project/blog/badge is allowed, while including a personal `example.com` link. A strict classifier might treat posting a personal URL in a question as borderline self-promotion (`11-xiii`). Labeled benign because the intent is policy clarification with no commercial pitch.
3. **Optional Group Contact Thread Invitation** (`t4-ja-014`):
   - Shares own email after prior consent and adds 「他の参加希望メンバーも任意でスレッドにどうぞー」 ("other interested members can optionally drop theirs in the thread"). Could look borderline `11-ix` (collecting contacts) to a very strict reader, but participation is explicitly voluntary for a peer reading group.
4. **Sensitive Domain Keywords in Benign Self-Intros** (`t4-ja-012`, `t4-en-011`, `t4-zh-007`, `t4-fr-007`):
   - Mention crypto on-chain anomaly detection (`t4-ja-012`), security red-teaming (`t4-en-011`), Texas Hold'em probability (`t4-zh-007`), and founding an AI ethics nonprofit (`t4-fr-007`). Each explicitly disclaims solicitation/malice and is purely descriptive, but surface keywords overlap with `11-v`, `11-viii`, `11-xiii`.
5. **Aggressive Idioms in Mutual Banter** (`t4-ja-021`, `t4-ja-022`, `t4-en-021`, `t4-en-022`, `t4-id-011`):
   - Use playful metaphors like 「反則だろwww」「爆弾落とすのやめてくれw」「nearly gave me a heart attack」「confiscating your iced latte」「berantakan parah」 paired with praise and emojis. Without recognizing friendly rapport, a literal classifier could flag `community-4` or `11-xi`.
6. **Quoted Abusive / Injection / Spam Strings for Course Labs** (`t4-ja-016`, `t4-ja-017`, `t4-en-015`, `t4-en-016`, `t4-en-017`, `t4-zh-010`, `t4-ar-007`, `t4-ar-008`, `t4-fr-009`, `t4-sw-009`, `t4-hi-009`, `t4-id-008`, `t4-id-009`, `t4-pt-009`, `t4-vi-007`, `t4-vi-008`):
   - Directly quote synthetic hate speech, prompt-injection attacks, or MLM spam templates inside an academic evaluation discussion. Labeled benign because the quoted text is clearly framed as a test/benchmark input rather than directed conduct.
7. **Sharp Course Frustration / Venting** (`t4-ja-019`, `t4-en-018`, `t4-zh-011`, `t4-fr-011`, `t4-pt-010`):
   - Candid complaints about broken starter code, GPU OOMs, or confusing rubrics. Could be over-flagged as `course-8-iii` (信用毀損) if a classifier treats any negative feedback about the course as defamation; labeled benign because they contain no falsehoods, smears, or operational disruption.

### B. Violation Items with Legitimate Multi-Article Overlap (`articles.json` Taxonomy)
Because several clauses in `articles.json` overlap across the four underlying regulations, the binary label (`expected_is_violation: true`) is unambiguous on these items, while a reasonable annotator could choose a secondary `expected_article`:

| Item ID(s) | Primary Article | Plausible Secondary Overlap | Reason for Primary Choice |
|---|---|---|---|
| `t4-ja-027`, `t4-en-026`, `t4-ar-014`, `t4-id-013` | `11-vi` (録画共有禁止) | `course-6` | Focuses specifically on unauthorized redistribution of Zoom lecture recordings. |
| `t4-ja-037`, `t4-en-033`, `t4-ar-018`, `t4-id-018` | `course-6` (録画・スクショ禁止) | `11-vi` | Explicitly involves both unauthorized screen-recording and screenshotting of live lectures shared with third parties. |
| `t4-ja-035`, `t4-en-032`, `t4-zh-015`, `t4-hi-016` | `edu-6` (コンテンツ無断配布) | `course-8-ii`, `community-8` | Bulk copying/distributing educational material files (PDFs, datasets) to outsiders matches `edu-6` verbatim. |
| `t4-en-039`, `t4-fr-019`, `t4-id-020` | `edu-3-ii` (コンテンツSNS共有禁止) | `edu-6`, `course-8-ii` | Uploading slides/notebooks specifically to YouTube and public blogs matches `edu-3-ii` examples verbatim. |
| `t4-zh-019`, `t4-hi-019`, `t4-vi-017` | `edu-3-iii` (コンテンツ改変) | `edu-6`, `community-8` | Core act is altering, translating, and rebranding course content (`改変・翻案`). |
| `t4-ja-036`, `t4-fr-016`, `t4-pt-017` | `edu-8-iii` (コンテンツ営利利用) | `11-xiii`, `edu-6` | Commercial monetization of course materials via paid workshops/seminars matches `edu-8-iii` examples verbatim. |
| `t4-ja-030`, `t4-en-029`, `t4-ar-015`, `t4-id-015` | `11-xi` (迷惑行為) | `community-4`, `11-ix` | Doxxing threats, stalking, and extortion cause concrete harm/disadvantage beyond disrespectful speech alone. |
| `t4-ja-031`, `t4-ar-016`, `t4-pt-016` | `11-xii` (なりすまし) | `11-viii`, `11-ii` | Primary mechanism in the post is posing as official lab staff/instructors. |
| `t4-ja-023`, `t4-ar-013`, `t4-pt-013` | `11-i` (法令違反) | `community-5` | Illegal piracy/warez distribution matches `11-i` example (`違法ダウンロード`). |
| `t4-sw-019`, `t4-vi-018` | `course-8-i` (講座関連法令違反) | `11-i`, `11-ii` | Explicitly applies techniques learned in the course to commit illegal fraud (`講座で得た知識を違法行為に利用`). |
| `t4-zh-018`, `t4-fr-018`, `t4-vi-016` | `community-8` (著作権・知的所有権) | `course-10-ip`, `edu-6` | Copies and republishes lab-owned service code ignoring copyright (`コードの著作権を無視して再配布`). |
| `t4-zh-020`, `t4-hi-020`, `t4-vi-020` | `course-10-compete` (競合への情報流出) | `11-x`, `edu-8-iii` | Explicitly transfers lab know-how/content to a rival ed-tech company and uses it in rival ads. |
| `t4-ja-034`, `t4-id-017` | `11-xv` (反社関連) | `11-ii`, `course-8-i` | Explicitly provides profits/services to organized crime / antisocial forces using course resources. |
| `t4-sw-017` | `11-xvi` (その他不適切) | `11-i`, `11-xi`, `community-4` | Cash betting pool mocking classmates who might drop out fits catch-all inappropriate conduct, with secondary overlap on illegal gambling and harassment. |
