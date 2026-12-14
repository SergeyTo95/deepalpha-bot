import sys
import unittest
from types import ModuleType
from unittest.mock import MagicMock, patch
from services.agentix_model_recovery import recover


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.conn=MagicMock()
        self.cur=self.conn.cursor.return_value
        self.cur.fetchone.return_value=(True,)
        self.cur.fetchall.return_value=[("job_1",),("job_2",)]
        db=ModuleType("db.database"); db.get_connection=MagicMock(return_value=self.conn)
        billing=ModuleType("services.developer_api_billing_service")
        billing.ensure_api_billing_tables=MagicMock()
        self.refund=billing.complete_api_job_failure=MagicMock()
        modules={"db":ModuleType("db"),"db.database":db,"services.developer_api_billing_service":billing}
        ctx=patch.dict(sys.modules,modules);ctx.start();self.addCleanup(ctx.stop)

    def test_default_dry_run(self):
        result=recover()
        self.assertEqual(result["candidates"],2)
        self.assertFalse(result["applied"])
        self.refund.assert_not_called()
        self.conn.close.assert_called_once()

    def test_busy_never_scans_or_refunds(self):
        self.cur.fetchone.return_value=(False,)
        self.assertTrue(recover(apply=True)["busy"])
        self.cur.fetchall.assert_not_called()
        self.refund.assert_not_called()

    def test_apply_uses_reserved_only_and_counts_failure(self):
        self.refund.side_effect=[{},RuntimeError("fixture")]
        result=recover(apply=True)
        self.assertEqual((result["refunded"],result["failed"]),(1,1))
        self.assertEqual(self.refund.call_count,2)
        for call in self.refund.call_args_list:
            self.assertEqual(call.kwargs,{"reserved_only":True})
        sql=" ".join(str(c.args[0]) for c in self.cur.execute.call_args_list)
        self.assertIn("r.status='reserved'",sql)
        self.assertIn("INTERVAL '30 minutes'",sql)
        self.assertIn("pg_advisory_unlock",sql)

    def test_invalid_batch_limits(self):
        for limit in (0,101,True):
            with self.assertRaises(ValueError): recover(limit=limit)

if __name__=="__main__": unittest.main()
