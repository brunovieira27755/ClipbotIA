import unittest
from destination_status import destination,native_link
class Tests(unittest.TestCase):
    def check(self,state,row=None,outer="completed",other=None,network="tiktok",mismatch=False):
        payload={"request_id":"assigned-456","external_id":"rabbit-1","status":outer,"results":[] if row is None else [{"platform":network,**row}]}
        if other:payload["results"].append(other)
        if mismatch:payload["external_id"]="rabbit-other"
        got=destination(payload,network,request_id="assigned-456",external_id="rabbit-1")
        self.assertEqual(got.state,state)
        return got
    def test_provider_link_not_public_proof(self):
        self.assertEqual(self.check("provider_link",{"success":True,"post_url":"https://www.tiktok.com/@bruno/video/1234567890?tracking=private"}).native_link,"https://www.tiktok.com/@bruno/video/1234567890")
    def test_inbox_wins_even_with_link(self):
        self.check("needs_creator",{"success":True,"fallback_to_inbox":True,"post_url":"Video sent to Inbox (No Public URL)"})
        self.check("needs_creator",{"success":True,"fallback_to_inbox":True,"post_url":"https://www.tiktok.com/@bruno/video/1234567890"})
    def test_deliberate_inbox_is_not_direct(self):
        self.check("needs_creator",{"success":True,"post_url":None,"platform_post_id":"v_inbox_file~fixture"})
    def test_failed_and_skipped(self):
        self.check("failed_reported",{"success":False,"status":"failed"})
        self.check("not_sent",{"success":False,"skipped":True})
    def test_late_id_requires_another_status_read_not_another_upload(self):
        self.check("awaiting_proof",{"success":True,"platform_post_id":"temp","post_url":None})
        self.check("provider_link",{"success":True,"platform_post_id":"1234567890","post_url":"https://www.tiktok.com/@bruno/video/1234567890"})
    def test_wrong_destination_or_duplicate_is_not_a_result(self):
        self.check("unconfirmed",other={"platform":"youtube","success":True})
        self.check("unconfirmed",{"success":True},other={"platform":"tiktok","success":True})
    def test_mismatched_job(self):
        self.check("unconfirmed",{"success":True},mismatch=True)
    def test_one_dest_failure_does_not_overwrite_other_provider_evidence(self):
        self.check("provider_link",{"success":True,"post_url":"https://youtu.be/0123456789a"},other={"platform":"instagram","success":False,"status":"failed"},network="youtube")
    def test_retry_evidence_needs_separate_reconciliation(self):
        self.check("processing",{"success":False,"retried_in":{"request_id":"retry","success":True,"post_url":"https://www.tiktok.com/@bruno/video/1234567890"}})
    def test_unknown_terminal_wrapper_and_running(self):
        self.check("unconfirmed")
        self.check("processing",outer="in_progress")
        self.check("processing",{"success":True,"status":"processing"})
    def test_url_validation(self):
        for url in ("https://www.tiktok.com.evil.invalid/@b/video/1234567890","javascript:alert(1)","https://x@www.tiktok.com/@b/video/1234567890","https://www.tiktok.com/@b/video/1234567890#fragment","https://www.tiktok.com/other"):
            self.assertIsNone(native_link("tiktok",url))
        self.assertEqual(native_link("youtube","https://www.youtube.com/watch?t=3&v=0123456789a"),"https://www.youtube.com/watch?v=0123456789a")
if __name__=="__main__":unittest.main()
