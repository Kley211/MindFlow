# MindFlow Known Issues

- V1 remains local and single-user; authentication and multi-user authorization are out of scope.
- Metrics are process-local and reset when the API restarts.
- PDF page navigation depends on the browser's built-in PDF viewer.
- Embedding cost is not included in the current estimated-cost field.
- V1.1 real-corpus RAG thresholds have not yet been approved; the checked-in dataset is structurally validated only.
- V1.1 fault-drill and isolated backup/restore evidence still requires execution against the user's Docker environment.
