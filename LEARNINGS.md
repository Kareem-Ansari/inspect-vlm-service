# Learnings

Two lines a day: what broke and how I fixed it.

## Dec 14

- My first two requests to the container failed with "Connection reset by peer". The server was up but the model was still loading. Lesson: a service needs a readiness check that is separate from "the process is running"; adding `/ready` is next.
- The same answer took about 395 ms on the Mac and about 870 ms in Docker. Docker on macOS runs in a Linux virtual machine with fewer cores. Lesson: always say where a latency number was measured.
- Under load, response time went from 0.84 s (1 user) to 11 s (10 users) while throughput stayed near 0.8 requests per second. The model handles one request at a time, so the extra time is queueing, not slower inference.
- The same request took 0.4 s on the Mac, 0.9 s in Docker and 2.1 s on the live Space (2 shared vCPUs). A long answer took 6 s: latency follows the number of tokens generated, which is why the service caps answer length.
- Grafana showed a 31 s 95th percentile while Locust measured 21 s. Prometheus estimates percentiles from histogram buckets, and my buckets jumped from 16 s to 32 s, so every answer under load fell into one bucket. Fixed by adding finer buckets where the values actually land.
