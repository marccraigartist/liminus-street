import unittest
from unittest.mock import patch, Mock
import post

STAMP='2026-12-25T18'
CAR='123456'
MEDIA='987654'

class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.sleep=patch.object(post.time,'sleep').start()
        self.addCleanup(patch.stopall)
        self.save=patch.object(post,'save_pending').start()
        self.verified=patch.object(post,'verified_id',return_value=None).start()
        self.confirm=patch.object(post,'confirm_publication',return_value=MEDIA).start()
        self.wait=patch.object(post,'wait_ready').start()
        self.api=patch.object(post,'api').start()
        self.api.side_effect=lambda method,path,**kw: {'status_code':'FINISHED'} if method=='GET' else {'id':MEDIA}

    def posts(self): return [c for c in self.api.call_args_list if c.args[0]=='POST']

    def test_success_wait_and_verify(self):
        self.assertEqual(post.publish_container(STAMP,CAR),MEDIA)
        self.sleep.assert_any_call(15)
        self.confirm.assert_called_once_with(STAMP,MEDIA)
        self.assertEqual(len(self.posts()),1)
        self.save.assert_any_call({'hour':STAMP,'container':CAR,'phase':'uncertain'})
        self.save.assert_called_with(None)

    def test_not_ready_retries_same_container(self):
        self.api.side_effect=[{'status_code':'FINISHED'},post.ApiError(400,9007,2207027),post.ApiError(400,9007,2207027),{'id':MEDIA}]
        self.assertEqual(post.publish_container(STAMP,CAR),MEDIA)
        self.assertEqual(len(self.posts()),3)
        self.assertTrue(all(c.kwargs['creation_id']==CAR for c in self.posts()))
        self.sleep.assert_any_call(30)

    def test_no_duplicate(self):
        self.verified.return_value=MEDIA
        self.assertEqual(post.publish_container(STAMP,CAR),MEDIA)
        self.api.assert_not_called()
        self.save.assert_called_once_with(None)

    def test_lost_response_reconciles_without_retry(self):
        self.api.side_effect=[{'status_code':'FINISHED'},post.ApiError(0)]
        self.assertEqual(post.publish_container(STAMP,CAR),MEDIA)
        self.assertEqual(len(self.posts()),1)
        self.confirm.assert_called_once_with(STAMP,None)

    def test_lost_response_no_visible_post_retains_pending(self):
        self.api.side_effect=[{'status_code':'FINISHED'},post.ApiError(503)]
        self.confirm.return_value=None
        with self.assertRaises(RuntimeError): post.publish_container(STAMP,CAR)
        self.assertEqual(len(self.posts()),1)
        self.save.assert_called_with({'hour':STAMP,'container':CAR,'phase':'uncertain'})

    def test_uncertain_resume_never_reposts(self):
        self.assertEqual(post.publish_container(STAMP,CAR,'uncertain'),MEDIA)
        self.api.assert_not_called()

    def test_readiness_exhausted_safe_for_next_run(self):
        self.api.side_effect=[{'status_code':'FINISHED'}]+[post.ApiError(400,9007,2207027)]*6
        with self.assertRaises(RuntimeError): post.publish_container(STAMP,CAR)
        self.assertEqual(len(self.posts()),6)
        self.save.assert_called_with({'hour':STAMP,'container':CAR,'phase':'ready'})

    def test_auth_failure_not_retried(self):
        self.api.side_effect=[{'status_code':'FINISHED'},post.ApiError(401,190)]
        with self.assertRaises(post.ApiError): post.publish_container(STAMP,CAR)
        self.assertEqual(len(self.posts()),1)

    def test_previous_container_expired(self):
        with patch.object(post,'load_pending',return_value={'hour':STAMP,'container':CAR,'phase':'ready'}):
            self.api.return_value={'status_code':'EXPIRED'}
            self.api.side_effect=None
            self.assertFalse(post.resume_pending())
            self.save.assert_called_once_with(None)

    def test_success_response_not_visible_retains_pending(self):
        self.confirm.return_value=None
        with self.assertRaises(RuntimeError): post.publish_container(STAMP,CAR)
        self.save.assert_called_with({'hour':STAMP,'container':CAR,'phase':'uncertain'})

    def test_published_container_not_reposted(self):
        self.api.side_effect=[{'status_code':'PUBLISHED'}]
        self.assertEqual(post.publish_container(STAMP,CAR),MEDIA)
        self.assertEqual(len(self.posts()),0)

    def test_prior_pending_recovery_consumes_the_run(self):
        with patch.object(post,'load_pending',return_value={'hour':STAMP,'container':CAR,'phase':'uncertain'}):
            self.assertTrue(post.resume_pending())
            self.api.assert_not_called()

if __name__=='__main__': unittest.main()
