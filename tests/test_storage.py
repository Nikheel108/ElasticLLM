from app.storage.database import Database
from app.schemas import InferenceRequest, QueuedRequest
def test_request_persistence(tmp_path):
    database=Database(str(tmp_path/"test.db")); database.initialize()
    req=QueuedRequest(InferenceRequest(prompt="persist me")); database.save_request(req)
    rows=database.rows("requests")
    assert rows[0]["request_id"]==req.request_id and rows[0]["prompt"]=="persist me"
