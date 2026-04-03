from clitick.api.client import TickTickClient

client = TickTickClient.from_env()

print(client.list_ongoing_tasks())
