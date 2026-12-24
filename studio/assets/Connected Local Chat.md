# Creative Studio: Connect local chat servers
     
1. In LM Studio, start its local server (default loopback port 1234). In llama.cpp, start llama-server with a compatible chat GGUF, bound to 127.0.0.1 (default port 8080).
2. In Creative Studio, open **Backends & Repositories → Discover local chat servers** and connect the verified port. For a different loopback port, use **Create backend → Connect OpenAI-compatible server**, then **Test connection**.
3. In desktop Chat, choose a model under **Connected local servers**. Conversation text and system settings are sent only to that explicitly selected loopback service. The app has no way to verify that another local process will not forward requests, so only connect servers you trust and configure for local inference.
4. For stale model lists, use **Test connection** again. Discovery confirms the protocol and model IDs, not the particular engine identity, loaded weights or guaranteed completion support.

This is a text-only connector: it does not send project files, attachments, tool requests, saved memory across chats, external web searches, or API keys. It is not an importer, cloud API client, downloader, or model runtime; the Windows installer supplies the app connector, not those third-party services. No servers or downloads are started automatically by this feature. Servers must expose unauthenticated loopback GET /v1/models and SSE POST /v1/chat/completions with OpenAI-style streaming; servers needing authorization are not supported. Usage is taken from server counters when available; tokens per second are shown only where server timing supports it. Auto continues to use original Creative Studio routing and does not select these connections.

Official upstream references:
- https://lmstudio.ai/docs/developer/openai-compat
- https://lmstudio.ai/docs/developer/openai-compat/models
- https://lmstudio.ai/docs/developer/api-changelog
- https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md

