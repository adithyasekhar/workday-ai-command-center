import argparse
import asyncio
import os
import sys

from src.mcp_server import main as server_main


def run_local_fallback() -> None:
    print("Workday AI Command Center local fallback")
    print("The MCP stdio server will not start in this environment.")
    print()
    print("Use this runner when a local terminal-only execution is required.")
    print("Set LOCAL_FALLBACK=false or omit --local to attempt launching the MCP server.")
    print()
    print("Example:")
    print("  python main.py --local")
    print("  LOCAL_FALLBACK=true python main.py")


def run_demo() -> None:
    """End-to-end run on bundled synthetic data: no tenant, no API keys."""
    from src.governance import Governance
    from src.tools.health_report import get_tenant_health_report

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # report uses emoji status markers

    print("DEMO MODE: synthetic data bundled in src/workday_client.py.")
    print("No Workday tenant is contacted and no API keys are needed.\n")
    print(get_tenant_health_report(demo=True))

    gov = Governance()
    print("GOVERNANCE CHECKS")
    for action in ("read_integration_status", "modify_payroll", "send_offer_letter"):
        r = gov.check_action(action, "demo")
        print(f"  {action:<24} -> {'ALLOWED' if r['allowed'] else 'REFUSED'} ({r['action']})")
    sample = {"integration_name": "Benefits_Feed_ADP", "ssn": "123-45-6789",
              "employee_id": "EMP0012345", "email": "jane.doe@example.com"}
    print("  masking before any model sees a record:")
    for key, value in gov.mask_data(sample).items():
        print(f"    {key:<17} {sample[key]!s:<22} -> {value}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Workday AI Command Center")
    parser.add_argument("--local", action="store_true", help="Run local fallback instead of starting the MCP server")
    parser.add_argument("--demo", action="store_true",
                        help="Run once on bundled synthetic data (no tenant, no keys) and print the report")
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    if args.demo:
        run_demo()
        sys.exit(0)
    local_fallback = args.local or os.getenv("LOCAL_FALLBACK", "false").lower() in ("1", "true", "yes")
    if local_fallback:
        run_local_fallback()
        sys.exit(0)

    try:
        asyncio.run(server_main())
    except Exception as exc:
        print("Unable to start the MCP stdio server. Falling back to local runner.")
        print(f"Error: {exc}")
        print()
        run_local_fallback()
