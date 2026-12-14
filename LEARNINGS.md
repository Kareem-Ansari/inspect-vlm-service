# Learnings

Two lines a day: what broke and how I fixed it.

## Dec 14

- My first two requests to the container failed with "Connection reset by peer". The server was up but the model was still loading. Lesson: a service needs a readiness check that is separate from "the process is running"; adding `/ready` is next.
- The same answer took about 395 ms on the Mac and about 870 ms in Docker. Docker on macOS runs in a Linux virtual machine with fewer cores. Lesson: always say where a latency number was measured.
- Under load, response time went from 0.84 s (1 user) to 11 s (10 users) while throughput stayed near 0.8 requests per second. The model handles one request at a time, so the extra time is queueing, not slower inference.
- Hugging Face now charges for Docker Spaces, so the guide's deployment step is no longer free. Shipped with a one-command Docker run instead.
