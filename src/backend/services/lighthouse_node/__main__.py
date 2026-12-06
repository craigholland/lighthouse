"""Reserve the independent Node entry point without presenting an unwired server.

MVP-03B composes worker-local PostgreSQL Services, shared Redis/readiness state,
gRPC, SDK Streamable HTTP and narrow FastAPI health in this process. Compose owns
its lifecycle. The contract increment deliberately cannot launch a healthy fake.
"""


def main() -> None:
    """Stop explicitly until the approved concrete Node composition is installed."""
    raise SystemExit("MVP-03B: Node infrastructure and listener composition are not implemented")


if __name__ == "__main__":
    main()
