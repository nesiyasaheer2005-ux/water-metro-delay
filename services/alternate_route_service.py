from services.route_service import get_all_routes

def suggest_alternate(selected_route):
    routes = get_all_routes()
    src, dest = selected_route.split("-")

    alternates = []

    for r in routes:
        if r == selected_route:
            continue
        if src in r or dest in r:
            alternates.append(r)

    return alternates[:3]
