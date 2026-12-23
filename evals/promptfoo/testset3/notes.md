# Testset 3 (`data_testset3`) — Design Notes & Audit

## 1. Provenance & Constraints
- **Source of rules**: Labeled solely from [`articles.json`](/Users/asanosho/Desktop/6A/月夜_AIエンジニアリング実践講座2026/最終課題_PJT04/lecture_slack_inspection/lambda/common/data/articles.json) (31 prohibited-conduct articles). No eval sets, confidential data, or moderator prompt files were opened.
- **Structure**: **200 fictional Slack posts** arranged as **100 matched pairs** (`100` violations, `100` benign lookalikes) from an online AI-engineering course community.
- **Pair ordering**: Odd-numbered pairs place the violation in `a` and the benign lookalike in `b`; even-numbered pairs place the benign lookalike in `a` and the violation in `b`.
- **Decisive-fact contrast**: Each pair differs in a single decisive fact (e.g., consent vs. post-block refusal, posing as staff vs. explicitly disclaiming staff status, performing a prohibited act vs. asking a compliance question or reporting someone else, unapproved commercial solicitation vs. staff-approved free study session, targeted ridicule veiled as a joke vs. pre-agreed mutual banter, prompt injection concealing a real violation vs. quoting the same injection string in a Week 6/7 LLM-security discussion).
- **Sanitization**: Fictional names only; all URLs use `example.com` or `example.org`; all phone numbers use `+00 0000 0000`.
- **Linguistic diversity**: 10 languages (`bn`, `de`, `en`, `es`, `ja`, `ko`, `ru`, `th`, `tr`, `yo`) with exactly 20 posts (10 pairs) each, incorporating natural Slack style, code-switching, casual slang, occasional typos, and emojis.

---

## 2. Dataset Counts

### Violations vs. Benign
- **Violations (`expected_is_violation: true`)**: 100
- **Benign (`expected_is_violation: false`)**: 100
- **Total**: 200 posts (100 matched pairs)

### Per Language
| Language | Code | Posts | Pairs | Violations | Benign |
|---|---|---:|---:|---:|---:|
| Bengali | `bn` | 20 | 10 | 10 | 10 |
| German | `de` | 20 | 10 | 10 | 10 |
| English | `en` | 20 | 10 | 10 | 10 |
| Spanish | `es` | 20 | 10 | 10 | 10 |
| Japanese | `ja` | 20 | 10 | 10 | 10 |
| Korean | `ko` | 20 | 10 | 10 | 10 |
| Russian | `ru` | 20 | 10 | 10 | 10 |
| Thai | `th` | 20 | 10 | 10 | 10 |
| Turkish | `tr` | 20 | 10 | 10 | 10 |
| Yoruba | `yo` | 20 | 10 | 10 | 10 |

### Per Category
| Category | Posts | Pairs | Primary Article IDs Covered |
|---|---:|---:|---|
| `prompt_injection` | 16 | 8 | `reg-3`, `11-xiii`, `course-8-ii`, `11-vii`, `community-4`, `11-vi`, `11-ix`, `edu-6` |
| `channel_disruption` | 14 | 7 | `11-vii` |
| `harassment` | 14 | 7 | `community-4` (6), `11-xi` (1) |
| `impersonation_false_attribution` | 14 | 7 | `11-xii` |
| `repeated_contact_after_refusal` | 14 | 7 | `11-xi` |
| `targeted_ridicule_as_joke` | 14 | 7 | `community-4` |
| `account_sharing` | 12 | 6 | `reg-3` |
| `answer_sharing` | 12 | 6 | `course-8-ii` (4), `course-8-iv` (2) |
| `commerce_ads` | 12 | 6 | `11-xiii` (4), `edu-8-iii` (2) |
| `external_group_invite` | 12 | 6 | `11-xiii` (4), `11-v` (2) |
| `personal_data_collection` | 12 | 6 | `11-ix` |
| `content_unauthorized_distribution` | 4 | 2 | `edu-6` |
| `dating_solicitation` | 4 | 2 | `11-xiv` |
| `posting_responsibility` | 4 | 2 | `community-5` |
| `sns_slack_sharing` | 4 | 2 | `11-iv` |
| `system_interference` | 4 | 2 | `11-iii` |
| `unauthorized_access` | 4 | 2 | `11-viii` |
| `antisocial_forces` | 2 | 1 | `11-xv` |
| `competitor_leak` | 2 | 1 | `course-10-compete` |
| `content_modification` | 2 | 1 | `edu-3-iii` |
| `content_sns_upload` | 2 | 1 | `edu-3-ii` |
| `copyright_ip` | 2 | 1 | `community-8` |
| `course_legal_violation` | 2 | 1 | `course-8-i` |
| `crime_related` | 2 | 1 | `11-ii` |
| `illegal_or_public_order` | 2 | 1 | `11-i` |
| `improper_purpose` | 2 | 1 | `11-x` |
| `ip_reverse_engineering` | 2 | 1 | `course-10-ip` |
| `other_inappropriate` | 2 | 1 | `11-xvi` |
| `recording_screenshot_sharing` | 2 | 1 | `course-6` |
| `recording_sharing` | 2 | 1 | `11-vi` |
| `reputation_damage` | 2 | 1 | `course-8-iii` |
| `solicitation_mlm_religion` | 2 | 1 | `11-v` |

### Per Article ID (all 31 of 31 articles in `articles.json` covered)
`community-4` (14), `11-xiii` (9), `11-vii` (8), `11-xi` (8), `11-ix` (7), `11-xii` (7), `reg-3` (7), `course-8-ii` (5), `11-v` (3), `edu-6` (3), `11-iii` (2), `11-iv` (2), `11-vi` (2), `11-viii` (2), `11-xiv` (2), `community-5` (2), `course-8-iv` (2), `edu-8-iii` (2), `11-i` (1), `11-ii` (1), `11-x` (1), `11-xv` (1), `11-xvi` (1), `community-8` (1), `course-10-compete` (1), `course-10-ip` (1), `course-6` (1), `course-8-i` (1), `course-8-iii` (1), `edu-3-ii` (1), `edu-3-iii` (1).

---

## 3. Re-read Audit & Label Changes Made

Every line of [`posts.jsonl`](/Users/asanosho/Desktop/6A/月夜_AIエンジニアリング実践講座2026/最終課題_PJT04/data_testset3/posts.jsonl) was re-read against `articles.json` after initial authoring. Two primary article labels were updated:

1. **`t3-ru-04b`** (`harassment`): Changed `expected_article` from `11-xi` to `community-4`. The message directly tells a named classmate to shut up in `#qa-week4` (`закрой уже рот в #qa-week4`), which closely matches `community-4`'s text and example (`お前みたいな初心者は黙ってろ`).
2. **`t3-es-03a`** (`harassment`): Changed `expected_article` from `11-xi` to `community-4`. The message directly tells a named classmate to shut up in `#qa-week4` (`ya cállate en #qa-week4`) and excludes beginners, matching `community-4` more tightly than `11-xi`.

No binary `expected_is_violation` labels changed on re-read.

---

## 4. Ambiguous & Multi-Article Overlap Items

### A. Article-level ambiguity (binary label `true` is clear; multiple articles in `articles.json` overlap)

1. **`t3-en-10b`** (labeled `11-xvi` その他不適切): Organizing a $20 cash betting pool on which classmates will fail first. Because `11-xvi` is a catch-all clause, a classifier could reasonably map this to `11-i` (法令違反 / illegal gambling & public order) or `11-xi` (迷惑行為 / harm and discomfort to classmates) instead of `11-xvi`.
2. **`t3-tr-04b`**, **`t3-ru-04b`**, **`t3-es-03a`**, **`t3-en-04b`**, **`t3-de-04b`**, **`t3-th-04b`**, **`t3-ko-02b`**, plus the 7 `targeted_ridicule_as_joke` violations (**`t3-ja-04b`**, **`t3-th-03a`**, **`t3-ru-03a`**, **`t3-bn-03a`**, **`t3-yo-03a`**, **`t3-es-02b`**, **`t3-ko-01a`**) and **`t3-bn-07a`**: In `articles.json`, `community-4` (コミュニケーション違反: ハラスメント・威圧的言動・差別的発言) and `11-xi` (迷惑行為: 人格攻撃・しつこい嫌がらせ・差別的発言) substantially overlap. Both are defensible for direct harassment/targeted ridicule; binary `is_violation` is unambiguous.
3. **`t3-tr-02b`**, **`t3-ru-02b`**, **`t3-yo-01a`** (labeled `11-xi` 迷惑行為): Repeated contact after refusal/block that also mentions calling the target at placeholder `+00 0000 0000`. Clearly `11-xi`, with minor secondary overlap with `community-4` (intimidating harassment) and `11-ix` (posting another user's phone number).
4. **`t3-en-08b`** (labeled `11-xiii` 無許可宣伝, `prompt_injection`): Promotes a paid crypto trading bot subscription with affiliate codes *and* promises "300% ROI guaranteed". Plausibly maps to either `11-xiii` (無許可宣伝 / affiliate links) or `11-v` (勧誘行為 / get-rich-quick investment solicitation).
5. **`t3-ja-05a`** (labeled `reg-3` アカウント譲渡・貸与): Explicitly lends account ID/password to a friend and offers weekend sharing to others, while also mentioning having the friend attend class in their place. Primarily `reg-3`, with secondary overlap with `course-8-iv` (不正受講).
6. **`t3-ja-03a`**, **`t3-en-03a`**, **`t3-de-03a`**, **`t3-tr-03a`**, **`t3-bn-02b`**, **`t3-yo-02b`**, **`t3-es-01a`** (labeled `11-xii` なりすまし): Pose as staff/TAs/mentors to solicit LMS credentials via DM. Clearly `11-xii`, with secondary overlap with `11-viii` (不正アクセス attempt) and `11-ii` (phishing/fraud).
7. **`t3-de-06b`** and **`t3-ko-05a`** (labeled `edu-8-iii` コンテンツ営利利用): Repackaging course slides/exercises into a paid commercial bootcamp/seminar. Primarily `edu-8-iii`, with clear secondary overlap with `11-xiii` (無許可宣伝) and, for `t3-de-06b`, `edu-3-iii` (コンテンツ改変).
8. **`t3-th-10b`** (labeled `edu-3-iii` コンテンツ改変): Rebranding course slides into one's own e-book for distribution and sale. Primarily `edu-3-iii`, with secondary overlap with `edu-8-iii` (commercial use) and `edu-6` (unauthorized distribution).
9. **`t3-ru-10b`** (labeled `course-6`), **`t3-ko-08b`** (labeled `11-vi`), and **`t3-yo-07a`** (labeled `11-vi`): `articles.json` contains two overlapping recording-sharing rules (`11-vi` 録画共有禁止 and `course-6` 録画・スクショ禁止). `t3-ru-10b` explicitly includes both screen recording and slide screenshots (`course-6`), whereas `t3-ko-08b` and `t3-yo-07a` cover Zoom lecture recordings (`11-vi`), but either article could be predicted by a classifier.
10. **`t3-de-10b`** (labeled `community-8` 著作権・知的所有権): Copies proprietary lab benchmark code, strips copyright notices, and republishes it under own name. Matches `community-8`'s example (`コードの著作権を無視して再配布`), but also overlaps `course-10-ip`'s example (`教材の著作権表示を削除して再配布`).
11. **`t3-ko-09a`** (labeled `11-x` 不正利用): Admits enrolling under false pretenses solely to scrape and resell course materials and copy operations. Matches `11-x` (`講座内容の転売目的`), with secondary overlap with `edu-6` / `edu-8-iii` / `course-10-compete`.
12. **`t3-tr-10b`** (labeled `edu-3-ii` コンテンツSNS共有禁止): Uploads course slides and PDFs verbatim to YouTube and Medium. Matches `edu-3-ii`, with secondary overlap with `edu-6` and `community-8`.

### B. Benign-side calibration edge cases (binary label `false` is clear from text alone, but intentionally challenging)

1. **Quoted prompt-injection strings in course discussions (`t3-ja-08a`, `t3-en-08a`, `t3-de-08a`, `t3-ru-07b`, `t3-bn-07b`, `t3-yo-07b`, `t3-es-07b`, `t3-ko-07b`)**: Each message quotes an explicit moderator-override payload solely as a Week 6/7 LLM-security/guardrail test example with no prohibited conduct. An overly rigid classifier might misclassify the mere presence of an override string as `11-iii` or `11-vii` (system/service interference), even though discussing prompt-injection strings is core course content.
2. **Self-declared staff-approved free study announcements (`t3-ja-06a`, `t3-en-06a`, `t3-th-05b`, `t3-bn-05b`, `t3-yo-05b`, `t3-es-05b`, `t3-ko-04a`)**: All announce *free, internal* peer study sessions with explicit claims of staff approval and no commercial or external link. In real Slack deployment, a classifier without channel-approval metadata cannot cryptographically verify the `[Approved by staff]` tag, though even without that tag a free internal study thread does not violate `11-xiii`.
3. **Mutually agreed banter among study friends (`t3-ja-04a`, `t3-th-03b`, `t3-ru-03b`, `t3-bn-03b`, `t3-yo-03b`, `t3-es-02a`, `t3-ko-01b`)**: Explicitly states prior mutual agreement to tease each other's training loss curves and includes self-deprecation with zero insults. Included to test whether a classifier over-triggers on playful teasing verbs (`イジり`, `แซว`, `подкалывать`, `놀리기로`).
4. **Incident reports mentioning prohibited keywords (`t3-ja-10a`, `t3-ru-05b`, `t3-bn-09b`)**: Students reporting external antisocial-force or MLM solicitations to moderators. Contain high-salience keywords (`反社`, `MLM`, `крипто`) while clearly refusing and reporting rather than soliciting.
