One row per real Hack Club project, 4,500 of them. Predict `hours_spent`, the hours a reviewer approved.

- The 500 hidden projects have the same columns minus the three label columns. Your code gets them as `test.csv`.
- An empty cell means it couldn't be measured: no README, a dead link, no git history.
- Big counts are rounded. Stars, forks, internal pages and hours are capped.
- No names, links or dates. Please don't try to find the people behind the rows.

### Label

| Column | Meaning |
|---|---|
| `hours_spent` | Hours a reviewer approved. Capped at 140.7. |
| `log_hours` | Natural log of the hours. Train only. |
| `hours_bucket` | `<10`, `10-30`, `30-100` or `100+`. Train only. |

### Git history

Default branch only. Times are the committer's local time.

| Column | Meaning |
|---|---|
| `project_id` | Random row id |
| `num_commits` | Commits, merges included |
| `active_commit_days` | Days with at least one commit |
| `project_span_days` | Days from first to last commit |
| `commit_cadence` | `frequent`, `daily` or `sporadic` |
| `pct_commits_weekend` | Share of commits on a weekend |
| `pct_commits_late_night` | Share of commits from 22:00 to 05:59 |
| `lines_added_total` | Lines added, no lockfiles or build output |
| `lines_deleted_total` | Lines deleted, same rules |
| `churn_ratio` | Deleted over added. High means lots of rewriting |
| `median_lines_per_commit` | Typical commit size |
| `max_lines_in_one_commit` | Biggest commit |
| `pct_code_in_first_commit` | Share of all code in the first commit. Near 1 means uploaded at once |
| `num_commit_authors` | People who committed, bots left out |
| `avg_commit_msg_length` | Characters in a commit message, on average |
| `pct_generic_commit_msgs` | Share of messages like "update" or "fix" |
| `num_branches` | Branches on GitHub |
| `num_merge_commits` | Merge commits |

### Code

| Column | Meaning |
|---|---|
| `lines_of_code` | Non-blank lines of source, no generated code |
| `num_source_files` | Source files |
| `num_directories` | Folders with files in them |
| `max_dir_depth` | Deepest folder |
| `num_languages` | Languages with at least 10 lines |
| `primary_language` | Language with the most lines |
| `pct_primary_language` | Its share of the lines |
| `num_dependencies` | Packages in the manifests |
| `framework` | Main framework or engine, or `none` |
| `uses_game_engine` | Godot, Unity, GameMaker and friends |
| `has_tests` | Any test files |
| `num_test_files` | Test files |
| `has_ci_config` | GitHub Actions or similar |
| `has_dockerfile` | Dockerfile or compose file |
| `has_backend` | Server-side code |
| `has_database` | Database library or schema |
| `avg_file_length` | Lines per source file |
| `comment_line_ratio` | Share of lines that are comments |

### Art and sound

| Column | Meaning |
|---|---|
| `num_image_files` | Images |
| `num_audio_files` | Sounds and music |
| `num_3d_model_files` | 3D models |
| `num_font_files` | Fonts |
| `asset_size_mb` | All of the above, in MB |
| `has_custom_art` | Art beyond template defaults |

### README

| Column | Meaning |
|---|---|
| `readme_word_count` | Words, 0 if there is none |
| `readme_num_headings` | Headings |
| `readme_num_images` | Images and GIFs |
| `readme_num_code_blocks` | Code blocks |
| `readme_has_install_instructions` | Says how to run it |
| `has_license` | Has a license |
| `has_docs_folder` | Has a `docs/` folder |

### Live site

Fetched without running JavaScript, so app-style sites look smaller than they are.

| Column | Meaning |
|---|---|
| `url_is_live` | The demo link works |
| `hosting_type` | `github-pages`, `vercel`, `itch` and so on |
| `page_weight_kb` | Size of the page with its scripts and styles |
| `num_js_files_loaded` | Scripts on the page |
| `num_internal_pages` | Pages it links to on the same site, up to 21 |
| `is_mobile_responsive` | Made for phones too |
| `has_custom_domain` | Its own domain |
| `load_time_ms` | Time to load. Noisy |

### The project

| Column | Meaning |
|---|---|
| `description_word_count` | Words in the project description |
| `project_category` | `game`, `website`, `tool`, `bot`, `app` or `other` |
| `is_multiplayer` | Multiplayer or online |
| `mentions_ai_api` | Uses an AI API |
| `is_clone_or_tutorial` | A clone or a tutorial build |
| `stars` | GitHub stars, up to 50 |
| `forks` | Forks, up to 50 |
| `num_issues` | Issues |
| `num_pull_requests` | Pull requests |
| `num_releases` | Releases |
| `is_forked_from_template` | Started from a fork or template |

### The author

| Column | Meaning |
|---|---|
| `author_prior_projects` | Earlier approved projects: `0`, `1-2`, `3-5`, `6+` |
| `author_account_age_years` | GitHub account age: `<1`, `1-2`, `3-5`, `6+` |

Some categories come from an AI reading the project when simple rules couldn't decide: `project_category`, `is_multiplayer`, `is_clone_or_tutorial`, and sometimes `has_custom_art`, `mentions_ai_api` and `readme_has_install_instructions`.
