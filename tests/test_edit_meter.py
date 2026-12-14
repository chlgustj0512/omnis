"""Offline only. Exercise the real inference serializer against a fake transport."""
import io,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256
import edit_meter as meter
from trial_separate import RESPONSES,lines,ROOT,read,MODEL,LOCK

class Fake:
    calls=0
    fail=False

    def open(self,req,**opts):
        self.calls+=1
        if self.fail:
            raise TimeoutError
        return io.BytesIO(b'{"message":{"content":"{}"},"prompt_eval_count":23,"eval_count":7}')


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=ROOT/"tmp")
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)/"call"
        self.fake=Fake()
        self.enterContext(patch.object(meter.driver.model_trials,"CLIENT",self.fake))
        self.cfg=read(LOCK)

    def call(self,seed=91):
        return meter.capture(self.p,[],seed,MODEL,self.cfg["split"])

    def test_all_held_payloads(self):
        traces=lines(RESPONSES)
        self.assertEqual(len(traces),201)
        for t in traces:
            body=meter.payload(MODEL,t["schema"],t["messages"],t["seed"])
            self.assertEqual(t["reply"]["requestHash"],sha256(body).hexdigest())
            self.assertEqual(t["reply"]["requestBytes"],len(body))
        self.assertEqual(self.fake.calls,0)

    def test_rejected_after_reply(self):
        with self.assertRaisesRegex(ValueError,"E_DOWNSTREAM"):
            self.call()
            raise ValueError("E_DOWNSTREAM")
        data=read(self.p/"meter.json")
        self.assertTrue(data["sent"])
        self.assertEqual([data["input"],data["output"]],[23,7])
        with self.assertRaises(FileExistsError):
            self.call()
        self.assertEqual(self.fake.calls,1)

    def test_wrong_seed_no_call(self):
        body=meter.payload(MODEL,self.cfg["split"],[],17)
        with patch.object(meter,"payload",return_value=body),self.assertRaisesRegex(ValueError,"E_REQUEST_BODY"):
            self.call(91)
        self.assertEqual(self.fake.calls,0)
        self.assertEqual(read(self.p/"failure.json")["tokenCost"],"no-model-call")

    def test_interrupted_transport(self):
        self.fake.fail=True
        with self.assertRaises(TimeoutError):
            self.call()
        self.assertEqual(self.fake.calls,1)
        self.assertEqual(read(self.p/"failure.json")["tokenCost"],"unknown")
        self.assertEqual(read(self.p/"dispatch.json")["seed"],91)


if __name__=="__main__":
    unittest.main()
