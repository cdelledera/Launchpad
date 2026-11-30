import unittest
from launchpad.learning import features, predict, split_series
from launchpad.scoring import score

class Learning(unittest.TestCase):
    def test_features_only_from_available_early_measurements(self):
        self.assertIsNone(features(score({"views":100,"age_hours":24})))
        self.assertIsNone(features(score({"age_hours":3})))
        f=features(score({"views":100,"age_hours":4,"likes":0}))
        self.assertEqual((f[3],f[5]),(0,1))
        self.assertAlmostEqual(predict({"name":"Persistence"},f),100)
        self.assertAlmostEqual(predict({"name":"Pace baseline"},f),600)

    def test_embargo_excludes_labels_unavailable_at_next_split(self):
        rows=[{"id":str(i),"early":(i*3600,[]),"target":((i+5)*3600,0,0)} for i in range(100)]
        train,val,test=split_series(rows)
        self.assertLess(max(x["target"][0] for x in train),min(x["early"][0] for x in val))
        self.assertLess(max(x["target"][0] for x in val),min(x["early"][0] for x in test))
        self.assertEqual(len(test),20)

    def test_known_model_serialization_predictions(self):
        tree={"left":[1,-1,-1],"right":[2,-1,-1],"f":[0,-2,-2],"threshold":[1.,-2.,-2.],"v":[0.,0.,1.]}
        a=predict({"name":"Random forest","trees":[tree]},[0.])
        b=predict({"name":"Gradient boosting","trees":[tree],"rate":.5,"bias":0.},[2.])
        self.assertEqual(a,0.);self.assertGreater(b,0.)
