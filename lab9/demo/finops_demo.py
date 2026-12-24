#!/usr/bin/env python3
"""Local FinOps API exercise: runs exclusively within Moto's in-process mocks."""
import json
import os
from pathlib import Path
from datetime import datetime, timezone
import boto3
import moto
from moto import mock_aws

# The mock context is required for every API call. No real credentials are read.
REGION = "us-east-1"
ACCOUNT = "123456789012"  # Moto's synthetic account
PROJECT = "technomarket"
REQUIRED = {"env", "project", "team", "cost_center"}
TAGS = {"Name": "technomarket-finops-demo", "env": "test",
        "project": PROJECT, "team": "platform", "cost_center": "education"}
BUDGET = {
    "BudgetName": "technomarket-lab9",
    "BudgetLimit": {"Amount": "1.00", "Unit": "USD"},
    "TimeUnit": "MONTHLY",
    "BudgetType": "COST",
}
THRESHOLDS = [("ACTUAL", 50.0), ("ACTUAL", 90.0), ("ACTUAL", 100.0),
              ("FORECASTED", 100.0)]
EMAIL = "lab9@example.invalid"

def label(tags):
    return {entry["Key"]: entry["Value"] for entry in tags or []}

def instances(ec2):
    return [i for r in ec2.describe_instances()["Reservations"] for i in r["Instances"]]

def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("PASS:", message)

def main():
    results = {"mode": "local Moto mock_aws; no cloud calls or charges",
               "timestamp_utc": datetime.now(timezone.utc).isoformat(),
               "moto": moto.__version__, "boto3": boto3.__version__,
               "region": REGION, "account": ACCOUNT}
    with mock_aws():
        # Explicit fake credentials and region, independent of host configuration.
        session = boto3.Session(aws_access_key_id="local-test",
                                aws_secret_access_key="local-test",
                                aws_session_token="local-test",
                                region_name=REGION)
        ec2 = session.client("ec2")
        budgets = session.client("budgets")
        root_tags = [{"Key": key, "Value": val} for key, val in TAGS.items()]
        defaults = ec2.describe_images(Owners=["amazon"])["Images"]
        if not defaults:
            raise RuntimeError("No mock AMI available")
        image = defaults[0]["ImageId"]

        def launch(tagged):
            launch_args = dict(ImageId=image, InstanceType="t3.micro",
                               MinCount=1, MaxCount=1,
                               BlockDeviceMappings=[{
                                   "DeviceName": "/dev/sda1",
                                   "Ebs": {"VolumeSize": 8, "VolumeType": "gp3",
                                           "DeleteOnTermination": True}
                               }])
            if tagged:
                launch_args["TagSpecifications"] = [
                    {"ResourceType": "instance", "Tags": root_tags},
                    {"ResourceType": "volume", "Tags": root_tags}
                ]
            return ec2.run_instances(**launch_args)["Instances"][0]["InstanceId"]

        demo = launch(True)
        untagged = launch(False)
        state = instances(ec2)
        vm_rows = [{"id": i["InstanceId"], "state": i["State"]["Name"],
                    "type": i["InstanceType"], "tags": label(i.get("Tags"))}
                   for i in state]
        results["instances_before"] = vm_rows
        check(len(vm_rows) == 2, "Created exactly two mock instances.")
        demo_tags = next(i["tags"] for i in vm_rows if i["id"] == demo)
        check(all(demo_tags.get(k) == TAGS[k] for k in REQUIRED),
              "All four required tags match the project policy.")
        missing = [{"id": i["id"], "missing": sorted(REQUIRED - set(i["tags"]))}
                   for i in vm_rows if REQUIRED - set(i["tags"])]
        results["missing_tags"] = missing
        check(len(missing) == 1 and missing[0]["id"] == untagged,
              "Untagged mock instance is detected by the audit.")
        vols = ec2.describe_volumes()["Volumes"]
        results["volumes_before"] = [{"id": v["VolumeId"], "state": v["State"],
                                      "instance_ids": [a["InstanceId"] for a in v.get("Attachments", [])],
                                      "tags": label(v.get("Tags"))} for v in vols]
        demo_vols = [v for v in results["volumes_before"] if demo in v["instance_ids"]]
        check(bool(demo_vols) and all(REQUIRED <= set(v["tags"]) for v in demo_vols),
              "Demo EBS volume carries required tags as well.")

        notifications = [{
            "Notification": {"NotificationType": typ, "ComparisonOperator": "GREATER_THAN",
                             "Threshold": threshold, "ThresholdType": "PERCENTAGE"},
            "Subscribers": [{"SubscriptionType": "EMAIL", "Address": EMAIL}]
        } for typ, threshold in THRESHOLDS]
        budgets.create_budget(AccountId=ACCOUNT, Budget=BUDGET,
                              NotificationsWithSubscribers=notifications)
        budget = budgets.describe_budget(AccountId=ACCOUNT,
                                         BudgetName=BUDGET["BudgetName"])["Budget"]
        check(budget["BudgetLimit"]["Amount"] == "1.00" and
              budget["BudgetLimit"]["Unit"] == "USD",
              "Monthly mock budget limit equals USD 1.00.")
        actual = budgets.describe_notifications_for_budget(
            AccountId=ACCOUNT, BudgetName=BUDGET["BudgetName"])["Notifications"]
        got = {(n["NotificationType"], float(n["Threshold"])) for n in actual}
        check(got == set(THRESHOLDS),
              "All 50/90/100% ACTUAL and 100% FORECASTED notifications are configured.")
        results["budget"] = {"name": budget["BudgetName"],
                             "limit": budget["BudgetLimit"],
                             "time_unit": budget["TimeUnit"],
                             "notifications": []}
        for notification in sorted(actual, key=lambda n: (n["NotificationType"], n["Threshold"])):
            # Moto 5.2.7 does not implement DescribeSubscribersForNotification.
            # The synthetic email was passed in CreateBudget, not independently read back.
            results["budget"]["notifications"].append(
                {"type": notification["NotificationType"], "threshold": notification["Threshold"],
                 "requested_subscriber": EMAIL, "subscriber_verified": False})
        try:
            budgets.describe_subscribers_for_notification(
                AccountId=ACCOUNT, BudgetName=BUDGET["BudgetName"],
                Notification=notifications[0]["Notification"])
        except NotImplementedError:
            results["subscriber_readback"] = "NOT_IMPLEMENTED in Moto 5.2.7"
            print("LIMITATION: subscriber readback is not implemented; no email delivery tested.")
        else:
            results["subscriber_readback"] = "available; delivery still not tested"
        prior_vols = [v["id"] for v in results["volumes_before"]]
        ec2.terminate_instances(InstanceIds=[demo, untagged])
        after = instances(ec2)
        results["instances_after"] = [{"id": i["InstanceId"], "state": i["State"]["Name"]}
                                      for i in after]
        check(all(i["state"] == "terminated" for i in results["instances_after"]),
              "Both mock instances are terminated.")
        # Mock behavior may differ from AWS, so verify disks and delete any surviving detached test disks.
        remaining = ec2.describe_volumes()["Volumes"]
        manual = []
        for v in remaining:
            if v["VolumeId"] in prior_vols and v["State"] == "available":
                ec2.delete_volume(VolumeId=v["VolumeId"])
                manual.append(v["VolumeId"])
        remaining = ec2.describe_volumes()["Volumes"]
        results["manual_volume_cleanup"] = manual
        results["volumes_after"] = [{"id": v["VolumeId"], "state": v["State"]} for v in remaining]
        check(not any(v["id"] in prior_vols and v["state"] != "deleted" for v in results["volumes_after"]),
              "No live mock EBS volumes remain.")
        budgets.delete_budget(AccountId=ACCOUNT, BudgetName=BUDGET["BudgetName"])
        check(not budgets.describe_budgets(AccountId=ACCOUNT)["Budgets"], "Mock budget deleted.")
        results["budget_deleted"] = True
    results["limitations"] = [
        "Moto emulates API data and lifecycle; no actual EC2 or billing account.",
        "No spending metering, threshold evaluation or e-mail delivery was tested.",
        "IDs and timestamps below are generated during this local run."
    ]
    results["status"] = "PASS"
    output = Path(__file__).resolve().parent / "results.json"
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("PASS: all checks completed; results.json written.")

if __name__ == "__main__":
    main()
