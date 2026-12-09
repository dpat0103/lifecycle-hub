// Entry point of the Downstream App: a small internal business application that
// keeps its own users and roles and exposes a SCIM 2.0 endpoint so the hub can
// provision it. The API style and data access are open decisions (AGENTS.md
// Section 9, item 9), so no endpoints or services are registered yet.

var builder = WebApplication.CreateBuilder(args);

var app = builder.Build();

app.Run();
