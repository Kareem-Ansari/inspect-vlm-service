"""One JSON object per log line, so logs can be searched by field."""
import json
import logging


class JsonFormatter(logging.Formatter):
    def format(self, record):
        line = {"ts": self.formatTime(record), "level": record.levelname,
                "msg": record.getMessage(), **getattr(record, "fields", {})}
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line)


def setup():
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
