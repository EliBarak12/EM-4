"""Tool catalogs of popular real MCP servers (tool names and main parameters as published by each server).

Notation: params = {name: (json_type, description, required?)}. Descriptions are shortened.
"""

S, I, B, A, O = "string", "integer", "boolean", "array", "object"


def t(_name, _desc, **params):
    props, req = {}, []
    for k, (typ, d, *r) in params.items():
        props[k] = {"type": typ, "description": d} | ({"items": {"type": "string"}} if typ == A else {})
        if r and r[0]:
            req.append(k)
    return {"name": _name, "description": _desc, "inputSchema": {"type": "object", "properties": props, "required": req}}


SERVERS = {
    "github": {
        "domain": "GitHub's official MCP server (repos, issues, pull requests, code) for a mid-size SaaS company 'acme' with repos web-app, api, infra",
        "system": "You are a coding assistant connected to the user's GitHub (org: acme). Today is 2026-12-05. Be concise.",
        "tools": [
            t("search_repositories", "Search GitHub repositories", query=(S, "Search query", True)),
            t("get_file_contents", "Get contents of a file or directory", owner=(S, "Repo owner", True), repo=(S, "Repo name", True), path=(S, "Path", True), ref=(S, "Branch/sha")),
            t("list_issues", "List issues in a repository", owner=(S, "", True), repo=(S, "", True), state=(S, "open|closed|all"), labels=(A, "Labels"), since=(S, "ISO date")),
            t("get_issue", "Get an issue", owner=(S, "", True), repo=(S, "", True), issue_number=(I, "", True)),
            t("search_issues", "Search issues and PRs with GitHub search syntax", query=(S, "", True)),
            t("create_issue", "Create an issue", owner=(S, "", True), repo=(S, "", True), title=(S, "", True), body=(S, ""), labels=(A, ""), assignees=(A, "")),
            t("update_issue", "Update an issue (title, body, state, labels, assignees)", owner=(S, "", True), repo=(S, "", True), issue_number=(I, "", True), state=(S, ""), labels=(A, ""), assignees=(A, ""), title=(S, ""), body=(S, "")),
            t("add_issue_comment", "Comment on an issue or PR", owner=(S, "", True), repo=(S, "", True), issue_number=(I, "", True), body=(S, "", True)),
            t("list_pull_requests", "List pull requests", owner=(S, "", True), repo=(S, "", True), state=(S, "")),
            t("get_pull_request", "Get a pull request", owner=(S, "", True), repo=(S, "", True), pull_number=(I, "", True)),
            t("get_pull_request_files", "Files changed in a PR", owner=(S, "", True), repo=(S, "", True), pull_number=(I, "", True)),
            t("create_pull_request", "Open a pull request", owner=(S, "", True), repo=(S, "", True), title=(S, "", True), head=(S, "", True), base=(S, "", True), body=(S, "")),
            t("merge_pull_request", "Merge a pull request", owner=(S, "", True), repo=(S, "", True), pull_number=(I, "", True), merge_method=(S, "merge|squash|rebase")),
            t("search_code", "Search code across repositories", q=(S, "", True)),
            t("list_commits", "List commits on a branch", owner=(S, "", True), repo=(S, "", True), sha=(S, "Branch"), author=(S, "")),
            t("create_branch", "Create a branch", owner=(S, "", True), repo=(S, "", True), branch=(S, "", True), from_branch=(S, "")),
        ]},
    "slack": {
        "domain": "Slack MCP server for a 40-person startup workspace",
        "system": "You are the user's assistant connected to their company Slack workspace. Today is Saturday 2026-12-05. Never post without the user's OK. Be concise.",
        "tools": [
            t("slack_list_channels", "List public channels", limit=(I, ""), cursor=(S, "")),
            t("slack_get_channel_history", "Recent messages in a channel", channel_id=(S, "", True), limit=(I, "")),
            t("slack_get_thread_replies", "Replies in a thread", channel_id=(S, "", True), thread_ts=(S, "", True)),
            t("slack_search_messages", "Search messages across the workspace", query=(S, "", True)),
            t("slack_post_message", "Post a message to a channel", channel_id=(S, "", True), text=(S, "", True)),
            t("slack_reply_to_thread", "Reply in a thread", channel_id=(S, "", True), thread_ts=(S, "", True), text=(S, "", True)),
            t("slack_add_reaction", "Add an emoji reaction", channel_id=(S, "", True), timestamp=(S, "", True), reaction=(S, "", True)),
            t("slack_get_users", "List workspace users", limit=(I, "")),
            t("slack_get_user_profile", "A user's profile", user_id=(S, "", True)),
        ]},
    "stripe": {
        "domain": "Stripe's agent-toolkit MCP server for a small online course business",
        "system": "You are a billing assistant connected to the business's Stripe account. Today is 2026-12-05. Confirm before money moves. Be concise.",
        "tools": [
            t("create_customer", "Create a customer", name=(S, "", True), email=(S, "")),
            t("list_customers", "List customers", email=(S, "Filter by email"), limit=(I, "")),
            t("create_product", "Create a product", name=(S, "", True), description=(S, "")),
            t("list_products", "List products", limit=(I, "")),
            t("create_price", "Create a price for a product", product=(S, "", True), unit_amount=(I, "cents", True), currency=(S, "", True)),
            t("list_prices", "List prices", product=(S, ""), limit=(I, "")),
            t("create_payment_link", "Create a payment link for a price", price=(S, "", True), quantity=(I, "", True)),
            t("create_invoice", "Create a draft invoice for a customer", customer=(S, "", True), days_until_due=(I, "")),
            t("create_invoice_item", "Add an item to an invoice", customer=(S, "", True), price=(S, "", True), invoice=(S, "", True)),
            t("finalize_invoice", "Finalize a draft invoice", invoice=(S, "", True)),
            t("list_invoices", "List invoices", customer=(S, ""), limit=(I, "")),
            t("retrieve_balance", "Account balance"),
            t("create_refund", "Refund a payment intent (optionally partially)", payment_intent=(S, "", True), amount=(I, "cents")),
            t("list_payment_intents", "List payment intents", customer=(S, ""), limit=(I, "")),
            t("list_subscriptions", "List subscriptions", customer=(S, ""), status=(S, "")),
            t("update_subscription", "Update a subscription's items", subscription=(S, "", True), items=(A, "")),
            t("cancel_subscription", "Cancel a subscription", subscription=(S, "", True)),
            t("list_coupons", "List coupons"),
            t("create_coupon", "Create a coupon", name=(S, "", True), percent_off=(I, ""), amount_off=(I, ""), duration=(S, "once|repeating|forever")),
        ]},
    "postgres": {
        "domain": "the reference Postgres MCP server (read-only SQL) on an e-commerce analytics database (orders, customers, products, order_items, refunds, sessions)",
        "system": "You are a data assistant connected to the company's analytics Postgres (read-only). Today is 2026-12-05. Be concise.",
        "tools": [t("query", "Run a read-only SQL query", sql=(S, "SQL", True))]},
    "filesystem": {
        "domain": "the reference Filesystem MCP server, allowed directory /home/maya (a freelance designer's documents, invoices, client projects, photos)",
        "system": "You are an assistant with access to the user's files under /home/maya. Today is 2026-12-05. Be concise.",
        "tools": [
            t("read_text_file", "Read a text file", path=(S, "", True), head=(I, ""), tail=(I, "")),
            t("write_file", "Create or overwrite a file", path=(S, "", True), content=(S, "", True)),
            t("edit_file", "Line-based edits to a text file", path=(S, "", True), edits=(A, "[{oldText,newText}] as JSON strings", True)),
            t("create_directory", "Create a directory", path=(S, "", True)),
            t("list_directory", "List a directory", path=(S, "", True)),
            t("directory_tree", "Recursive JSON tree", path=(S, "", True)),
            t("move_file", "Move or rename", source=(S, "", True), destination=(S, "", True)),
            t("search_files", "Find files matching a glob pattern", path=(S, "", True), pattern=(S, "", True)),
            t("get_file_info", "Size, times, permissions", path=(S, "", True)),
        ]},
    "linear": {
        "domain": "Linear's MCP server for a product team (teams: Web, Mobile; cycles; projects)",
        "system": "You are the user's assistant connected to their Linear workspace. Today is 2026-12-05. Be concise.",
        "tools": [
            t("list_issues", "List issues with filters", team=(S, ""), assignee=(S, ""), state=(S, ""), project=(S, ""), query=(S, ""), limit=(I, "")),
            t("get_issue", "Get an issue by id (e.g. WEB-123)", id=(S, "", True)),
            t("create_issue", "Create an issue", title=(S, "", True), team=(S, "", True), description=(S, ""), assignee=(S, ""), priority=(I, "0-4"), labels=(A, ""), project=(S, ""), dueDate=(S, "")),
            t("update_issue", "Update an issue", id=(S, "", True), state=(S, ""), assignee=(S, ""), priority=(I, ""), dueDate=(S, ""), labels=(A, "")),
            t("create_comment", "Comment on an issue", issueId=(S, "", True), body=(S, "", True)),
            t("list_comments", "Comments of an issue", issueId=(S, "", True)),
            t("list_teams", "List teams"),
            t("list_projects", "List projects", team=(S, "")),
            t("list_cycles", "List cycles of a team", teamId=(S, "", True)),
            t("list_users", "List users", query=(S, "")),
            t("list_issue_statuses", "Workflow states of a team", team=(S, "", True)),
        ]},
    "gcal": {
        "domain": "a Google Calendar MCP server for a consultant with several calendars (work, personal, family)",
        "system": "You are the user's scheduling assistant connected to their Google Calendar. Today is Saturday 2026-12-05, timezone Asia/Jerusalem. Be concise.",
        "tools": [
            t("list_calendars", "List calendars"),
            t("list_events", "List events in a time range", calendarId=(S, "", True), timeMin=(S, "ISO", True), timeMax=(S, "ISO", True)),
            t("search_events", "Search events by text", calendarId=(S, "", True), query=(S, "", True), timeMin=(S, ""), timeMax=(S, "")),
            t("get_freebusy", "Free/busy for calendars", calendars=(A, "", True), timeMin=(S, "", True), timeMax=(S, "", True)),
            t("create_event", "Create an event", calendarId=(S, "", True), summary=(S, "", True), start=(S, "", True), end=(S, "", True), attendees=(A, "emails"), location=(S, ""), description=(S, ""), recurrence=(A, "RRULEs")),
            t("update_event", "Update an event", calendarId=(S, "", True), eventId=(S, "", True), summary=(S, ""), start=(S, ""), end=(S, ""), attendees=(A, ""), location=(S, "")),
            t("delete_event", "Delete an event", calendarId=(S, "", True), eventId=(S, "", True)),
        ]},
    "sentry": {
        "domain": "Sentry's MCP server for an org with projects web-frontend, api-backend, mobile-ios",
        "system": "You are an on-call assistant connected to the team's Sentry. Today is 2026-12-05. Be concise.",
        "tools": [
            t("find_organizations", "List organizations"),
            t("find_projects", "List projects", organizationSlug=(S, "", True)),
            t("search_issues", "Search issues (natural language or Sentry query)", organizationSlug=(S, "", True), naturalLanguageQuery=(S, "", True), projectSlug=(S, "")),
            t("get_issue_details", "Issue details with latest event and stacktrace", issueId=(S, "", True)),
            t("search_events", "Search/aggregate events", organizationSlug=(S, "", True), naturalLanguageQuery=(S, "", True)),
            t("update_issue", "Resolve/ignore/assign an issue", issueId=(S, "", True), status=(S, "resolved|ignored|unresolved"), assignedTo=(S, "")),
            t("find_releases", "List releases", organizationSlug=(S, "", True), projectSlug=(S, "")),
            t("analyze_issue_with_seer", "AI root-cause analysis of an issue", issueId=(S, "", True)),
        ]},
    "brave": {
        "domain": "the Brave Search MCP server (web and local search) used by a general consumer assistant",
        "system": "You are a helpful assistant with web search. Today is 2026-12-05. User is in Tel Aviv. Be concise.",
        "tools": [
            t("brave_web_search", "Web search", query=(S, "", True), count=(I, ""), offset=(I, "")),
            t("brave_local_search", "Local businesses and places", query=(S, "", True), count=(I, "")),
        ]},
    "airbnb": {
        "domain": "the OpenBnB Airbnb MCP server (search listings, listing details; no booking)",
        "system": "You are a travel assistant with Airbnb search. Today is 2026-12-05. Be concise.",
        "tools": [
            t("airbnb_search", "Search listings", location=(S, "", True), checkin=(S, ""), checkout=(S, ""), adults=(I, ""), children=(I, ""), infants=(I, ""), pets=(I, ""), minPrice=(I, ""), maxPrice=(I, ""), cursor=(S, "")),
            t("airbnb_listing_details", "Details of a listing", id=(S, "", True), checkin=(S, ""), checkout=(S, ""), adults=(I, "")),
        ]},
    "atlassian": {
        "domain": "Atlassian's MCP server (Jira + Confluence) for an IT department",
        "system": "You are the user's assistant connected to their company's Jira and Confluence. Today is 2026-12-05. Be concise.",
        "tools": [
            t("getVisibleJiraProjects", "Projects the user can see"),
            t("searchJiraIssuesUsingJql", "Search Jira with JQL", jql=(S, "", True), maxResults=(I, "")),
            t("getJiraIssue", "Get a Jira issue", issueIdOrKey=(S, "", True)),
            t("createJiraIssue", "Create a Jira issue", projectKey=(S, "", True), issueTypeName=(S, "", True), summary=(S, "", True), description=(S, ""), assignee_account_id=(S, "")),
            t("editJiraIssue", "Edit fields of an issue", issueIdOrKey=(S, "", True), fields=(O, "", True)),
            t("getTransitionsForJiraIssue", "Available transitions", issueIdOrKey=(S, "", True)),
            t("transitionJiraIssue", "Move an issue to another status", issueIdOrKey=(S, "", True), transition_id=(S, "", True)),
            t("addCommentToJiraIssue", "Comment on an issue", issueIdOrKey=(S, "", True), commentBody=(S, "", True)),
            t("lookupJiraAccountId", "Find a user's account id", searchString=(S, "", True)),
            t("searchConfluenceUsingCql", "Search Confluence with CQL", cql=(S, "", True)),
            t("getConfluencePage", "Get a Confluence page", pageId=(S, "", True)),
            t("createConfluencePage", "Create a page", spaceId=(S, "", True), title=(S, "", True), body=(S, "", True), parentId=(S, "")),
        ]},
}
