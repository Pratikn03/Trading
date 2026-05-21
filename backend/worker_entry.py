from backend.production.worker_service import build_service


if __name__ == "__main__":
    build_service().run_forever()
