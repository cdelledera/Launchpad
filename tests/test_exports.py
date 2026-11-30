import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from launchpad import export_store
from launchpad.security import Problem

class Exports(unittest.TestCase):
    def test_private_object_writes_ranges_and_scoped_delete(self):
        ws,job="1"*32,"2"*32; service=Mock()
        service.get_object.return_value={"Body":io.BytesIO(b"abcd"),"ContentLength":4,"ContentRange":"bytes 0-3/16"}
        service.delete_objects.return_value={}
        captured={}
        def capture(**kw): captured.update(key=kw["Key"],data=kw["Body"].read(),sse=kw["ServerSideEncryption"],condition=kw["IfNoneMatch"])
        service.put_object.side_effect=capture
        with patch.object(export_store,"client",return_value=service),tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/"render.mp4";f.write_bytes(b"fixture")
            export_store.upload("test-bucket",ws,job,1,f)
            self.assertEqual(captured,{"key":f"launchpad/exports/{ws}/{job}/1.mp4","data":b"fixture","sse":"AES256","condition":"*"})
            status,head,chunks=export_store.download("test-bucket",ws,job,1,"bytes=0-3")
            self.assertEqual((status,b"".join(chunks)),(206,b"abcd"))
            self.assertEqual(dict(head)["Content-Range"],"bytes 0-3/16")
            export_store.discard("test-bucket",ws,job,2)
            keys=service.delete_objects.call_args.kwargs["Delete"]["Objects"]
            self.assertEqual(len(keys),2);self.assertTrue(all(k["Key"].startswith(f"launchpad/exports/{ws}/{job}/") for k in keys))
            with self.assertRaises(Problem): export_store.object_key("bad",job,1)
