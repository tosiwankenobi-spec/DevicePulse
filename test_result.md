#====================================================================================================
# START - Testing Protocol - DO NOT EDIT OR REMOVE THIS SECTION
#====================================================================================================

# THIS SECTION CONTAINS CRITICAL TESTING INSTRUCTIONS FOR BOTH AGENTS
# BOTH MAIN_AGENT AND TESTING_AGENT MUST PRESERVE THIS ENTIRE BLOCK

# Communication Protocol:
# If the `testing_agent` is available, main agent should delegate all testing tasks to it.
#
# You have access to a file called `test_result.md`. This file contains the complete testing state
# and history, and is the primary means of communication between main and the testing agent.
#
# Main and testing agents must follow this exact format to maintain testing data. 
# The testing data must be entered in yaml format Below is the data structure:
# 
## user_problem_statement: {problem_statement}
## backend:
##   - task: "Task name"
##     implemented: true
##     working: true  # or false or "NA"
##     file: "file_path.py"
##     stuck_count: 0
##     priority: "high"  # or "medium" or "low"
##     needs_retesting: false
##     status_history:
##         -working: true  # or false or "NA"
##         -agent: "main"  # or "testing" or "user"
##         -comment: "Detailed comment about status"
##
## frontend:
##   - task: "Task name"
##     implemented: true
##     working: true  # or false or "NA"
##     file: "file_path.js"
##     stuck_count: 0
##     priority: "high"  # or "medium" or "low"
##     needs_retesting: false
##     status_history:
##         -working: true  # or false or "NA"
##         -agent: "main"  # or "testing" or "user"
##         -comment: "Detailed comment about status"
##
## metadata:
##   created_by: "main_agent"
##   version: "1.0"
##   test_sequence: 0
##   run_ui: false
##
## test_plan:
##   current_focus:
##     - "Task name 1"
##     - "Task name 2"
##   stuck_tasks:
##     - "Task name with persistent issues"
##   test_all: false
##   test_priority: "high_first"  # or "sequential" or "stuck_first"
##
## agent_communication:
##     -agent: "main"  # or "testing" or "user"
##     -message: "Communication message between agents"

# Protocol Guidelines for Main agent
#
# 1. Update Test Result File Before Testing:
#    - Main agent must always update the `test_result.md` file before calling the testing agent
#    - Add implementation details to the status_history
#    - Set `needs_retesting` to true for tasks that need testing
#    - Update the `test_plan` section to guide testing priorities
#    - Add a message to `agent_communication` explaining what you've done
#
# 2. Incorporate User Feedback:
#    - When a user provides feedback that something is or isn't working, add this information to the relevant task's status_history
#    - Update the working status based on user feedback
#    - If a user reports an issue with a task that was marked as working, increment the stuck_count
#    - Whenever user reports issue in the app, if we have testing agent and task_result.md file so find the appropriate task for that and append in status_history of that task to contain the user concern and problem as well 
#
# 3. Track Stuck Tasks:
#    - Monitor which tasks have high stuck_count values or where you are fixing same issue again and again, analyze that when you read task_result.md
#    - For persistent issues, use websearch tool to find solutions
#    - Pay special attention to tasks in the stuck_tasks list
#    - When you fix an issue with a stuck task, don't reset the stuck_count until the testing agent confirms it's working
#
# 4. Provide Context to Testing Agent:
#    - When calling the testing agent, provide clear instructions about:
#      - Which tasks need testing (reference the test_plan)
#      - Any authentication details or configuration needed
#      - Specific test scenarios to focus on
#      - Any known issues or edge cases to verify
#
# 5. Call the testing agent with specific instructions referring to test_result.md
#
# IMPORTANT: Main agent must ALWAYS update test_result.md BEFORE calling the testing agent, as it relies on this file to understand what to test next.

#====================================================================================================
# END - Testing Protocol - DO NOT EDIT OR REMOVE THIS SECTION
#====================================================================================================



#====================================================================================================
# Testing Data - Main Agent and testing sub agent both should log testing data below this section
#====================================================================================================

user_problem_statement: "DevicePulse device-health app. Verify all REAL (non-simulated) functionality works end-to-end, especially the newly added AI Health Coach (daily card + Pro chat with memory). Simulated scan/clean numbers are by design due to mobile OS sandboxing."

backend:
  - task: "AI Health Coach - daily card"
    implemented: true
    working: true
    file: "backend/server.py"
    stuck_count: 0
    priority: "high"
    needs_retesting: false
    status_history:
        -working: "NA"
        -agent: "main"
        -comment: "GET /api/coach/daily generates a personalized daily coaching card via Claude Sonnet 5, cached per user per day in coach_daily collection. Auth required (Bearer). Falls back gracefully if LLM unavailable."
        -working: true
        -agent: "testing"
        -comment: "PASS with real Claude Sonnet 5. Daily card returns valid fields, per-user per-day cache confirmed. 16/16 coach tests passed (iteration_6.json)."
  - task: "AI Health Coach - chat with memory"
    implemented: true
    working: true
    file: "backend/server.py"
    stuck_count: 0
    priority: "high"
    needs_retesting: false
    status_history:
        -working: "NA"
        -agent: "main"
        -comment: "POST /api/coach/chat persists user+assistant messages in coach_messages, builds memory context from cleanup history + recent conversation, uses Claude Sonnet 5. Rate-limited per user (10/min). GET /api/coach/history returns messages, DELETE /api/coach/history clears. All IDOR-safe (identity from token)."
        -working: true
        -agent: "testing"
        -comment: "PASS. Contextual replies with real LLM, memory continuity verified (2nd reply references prior context), history GET ordered, DELETE clears, 429 after 10 rapid calls, 401 without token on all coach endpoints. IDOR-safe, no _id leakage."
  - task: "Core endpoints regression (scan/clean/history/streak/forecast/ai recommendations/auth)"
    implemented: true
    working: true
    file: "backend/server.py"
    stuck_count: 0
    priority: "high"
    needs_retesting: true
    status_history:
        -working: true
        -agent: "main"
        -comment: "Existing endpoints previously working. Re-verify no regression after Coach additions."

frontend:
  - task: "AI Health Coach tab (daily card + chat UI)"
    implemented: true
    working: "NA"
    file: "frontend/app/(tabs)/coach.tsx"
    stuck_count: 0
    priority: "high"
    needs_retesting: true
    status_history:
        -working: "NA"
        -agent: "main"
        -comment: "New Coach tab with daily coaching card (free), quick-prompt chips, chat bubbles with memory. Chat Pro-gated on native (isSubscribed) but unlocked on web for preview/testing. Not yet tested."

metadata:
  created_by: "main_agent"
  version: "1.1"
  test_sequence: 1
  run_ui: false

test_plan:
  current_focus:
    - "Daily Pulse Check"
    - "Smart Nudges"
    - "Family Dashboard - remote optimize (Pro)"
    - "Duplicate photo AI - best shot selection"
  stuck_tasks: []
  test_all: false
  test_priority: "high_first"

agent_communication:
    -agent: "main"
    -message: "Added 4 new in-app features. BACKEND (self-verified via curl, all 200): (1) GET /api/pulse/today + POST /api/pulse/check - daily health score check + daily streak (pulse_checks collection). (2) GET /api/nudges - contextual smart nudges (reclaim/forecast/stale) based on cleanup history & storage. (3) POST /api/family/member/{id}/optimize - simulated remote optimize, bumps member health_score to 90-98 + last_optimized; GET/POST /family now include health_score+last_optimized. (4) GET /api/device/duplicates now returns photos[] with per-photo quality + best_index for AI best-shot pick. FRONTEND: Home has Daily Pulse card (tap to check, shows score+streak) and Smart Nudges list; Family screen shows per-member health score + 'Optimize remotely' button (Pro-gated on native, open on web); Duplicates shows AI best-shot badges. Please test backend endpoints (auth required, IDOR-safe) AND frontend flows. For frontend, seed a Mongo session token and set it in localStorage key used by authStorage, then navigate to Home/Family/Duplicates. Note: shareable cleanup report already existed in results.tsx (not part of this round)."

#====================================================================================================
# Update — 2026-11-21 audit-fix run (branch fix/devicepulse-audit)
#====================================================================================================
# The entries above predate the real-readings redesign: they describe retired
# endpoints (/api/pulse/today, /api/pulse/check, /api/family/member/{id}/optimize,
# simulated duplicate groups) that now return 410. The live contract is in
# backend/tests/ (isolated suite, mocked MongoDB + RevenueCat) and CHANGES.md.
#
# What changed in this run (all on branch fix/devicepulse-audit, HEAD 384c066):
# - ADDED backend/tests/test_verified_pro.py (18 tests): server-side Pro
#   verification against the mocked RevenueCat subscriber API (play_store
#   only, expiry/grace handling, sandbox gate, 502/503 paths, persistence).
# - ADDED backend/tests/test_real_readings.py (63 tests): POST /device/readings
#   validation, storage scoring, pulse caching, widget snapshot, forecast
#   slope, health trend, nudges from measured cache only, clean with no
#   invented scores.
# - REWROTE backend/tests/test_release_smoke.py, test_autoclean_scheduling.py,
#   test_auth_and_scoping.py, test_pulse.py, test_widget.py, test_nudges.py,
#   test_predictive_storage.py, test_coach.py, test_coach_insights.py,
#   test_cleanup_report.py, test_family_dashboard.py, test_push_notifications.py
#   to the current contract (Pro-gated via RevenueCat, no client-supplied
#   Pro flag, mocked push/LLM providers).
# - REWROTE test_duplicate_photo_ai.py, test_large_file_cleanup.py,
#   test_memory_boost.py, test_battery_optimizer.py, test_security_signals.py
#   as small 410-contract tests (401 without token, 410 with token).
# - DELETED backend/tests/test_features_iter7.py (tested endpoints that do
#   not exist) and backend/tests/backend_test.legacy.bak (dead backup).
# - FRONTEND: removed LogBox.ignoreAllLogs(true) from app/_layout.tsx (and
#   the now-unused LogBox import); paywall trial label now uses the numeric
#   price only (no US-formatted '$0.00' string check).
# - DOCS: README release 1.0.1/code 4 -> 1.0.4 (Android versionCode 7, iOS
#   buildNumber 6, per app.json); backend root()/healthz() version -> 1.0.4;
#   CHANGES.md stale paywall note corrected (paywall builds its list only
#   from the honest Pro tools/routines in src/pro-content.ts); PRO-SETUP.md
#   17 -> 18 isolated Pro tests; memory/revenuecat.md implementation notes
#   corrected (binding lives in src/lib/revenuecat.tsx, gating is
#   server-verified, no webhook receiver by design; Aug 17 prices marked
#   superseded, CA$3.99/mo + CA$29.99/yr proposal NOT approved).
# - NOT changed, by design: no RevenueCat webhook receiver (subscription
#   checks query the subscriber API directly); iOS purchases still cannot
#   unlock Pro (Android-only launch); Pro pricing untouched; no fake
#   pulse_daily/cleanup_reports rows deleted (deploy step for the owner).
#
# Verification (2026-11-21, isolated suite, this VM):
# - Full backend suite: 322 passed in 4.79s
#   (.venv/bin/python -m pytest -q -p no:cacheprovider; xdist -n 2 loadscope
#   per pytest.ini).
# - Frontend: npm run check (typecheck + lint + doctor) and Android bundle
#   export (npx expo export --platform android) — results recorded in the
#   final report to the parent agent.
# - NOT verified on a real phone; no real purchase tested (no paying
#   subscribers); Google Play submission / retest not started (owner's call).
