variable "region" {
  type        = string
  description = "AWS region for the public CloudFormation-template bucket."
}

variable "bucket_name" {
  type        = string
  description = "Globally unique bucket name. This bucket serves only public, non-secret CloudFormation templates."
}

variable "retained_template_keys" {
  type = set(string)
  # Previously published immutable templates remain available to existing
  # customer stacks and setup links. Append the formerly-current key before
  # publishing each later template revision.
  default = [
    "cloudformation/customer-discovery-role-600858c0ab944fd3f5aef06626ec5bc6ef9ed46352b418d87d651e05196bc11d.yaml",
    "cloudformation/customer-discovery-role-7e03683a397f0d4e2a5f68b9559d2790ff127e5513540457b47e9c4779b2b793.yaml",
    "cloudformation/customer-discovery-role-f3d9e1e5776fe147bbbc10107e41d221497f9b98c6b641eb8ac08467fd54aedb.yaml",
    "cloudformation/customer-discovery-role-8c5d1c82682b3bb90ff1f45d121b475e7b33b484f556feabafbf387c335aea4e.yaml",
    "cloudformation/customer-discovery-role-067561b0f2ab8c09b3a4f696392b1657775497e67d31ed3d28f1980503638576.yaml",
    "cloudformation/customer-discovery-role-49b325021d94ce244e96fa8fd65a6ea472278f38964b3a0a3a06f743ddec3548.yaml",
    "cloudformation/customer-discovery-role-7e0c9f54f090f667e500478a9389b519c7fb2d6edacb1547b754b11a5006c7dd.yaml",
    "cloudformation/customer-nova-apply-role-dc3a395673fdb26340d3c699df5b3072faf773a629e8ad084825b7aecf75cdf7.yaml",
    "cloudformation/customer-nova-apply-role-3800f4f91f974c219792d2e7b3ed89058dce71d08a2c735cccf0ee638505c2af.yaml",
    "cloudformation/customer-nova-apply-role-120fae085b9275e313bac3f38d236e11ef63430ce7953e26caa1418233cf05ab.yaml",
    "cloudformation/customer-nova-apply-role-54118c2e12a05b3442ca84c39575933b1f8da32f7552756016ba2912aa90040c.yaml",
    "cloudformation/customer-nova-apply-role-87da7374ba45440dad7517ebc33885b8397a0b03ea88672f1b984ece65627004.yaml",
    "cloudformation/customer-nova-apply-role-faa17f2a8a3cbcf123cb43cef1415a97fcf7d0e634f159cc17687c4550c91291.yaml",
    "cloudformation/customer-nova-apply-role-d55997250c1a726568623f8395fe3e55f68fd69963258300cd6b23e3827062d6.yaml",
    "cloudformation/customer-nova-apply-role-b030ad2170ad5edd435a1e93f6a0e44343ed6782e1e86473f8688c4e037b8cfb.yaml",
    "cloudformation/customer-nova-apply-role-1db0469cb1f50a23bdceee60e43e51712e4beefe9052af97611df1d164d40a0d.yaml",
    # Published by mistake: IAM rejects it (PR #809). Kept because published keys are immutable.
    "cloudformation/customer-nova-apply-role-281ccbea46df37b58fd81253e08fdd87dc2d69c9ec6f76935fac7d586b762b4f.yaml",
    "cloudformation/customer-nova-apply-role-d63e24c4a61a09d63649f4d6427e08be2575a2e88cf81daae20103f7210e83c8.yaml",
    "cloudformation/customer-nova-apply-role-a4745575f725f36cf0cbcf3d7b47269a1ab57294f4175549b61fa40f588c502d.yaml",
    "cloudformation/customer-nova-apply-role-b91016e026a2828600971cf5373a52909fe590f325c197a886218a2c23f3e29b.yaml",
    "cloudformation/customer-nova-apply-role-c7d6f126bd31f4267860942dcdda081266534b0d87e6e6fd1c8181ce0c6b3230.yaml",
    "cloudformation/customer-nova-apply-role-05974b90b50f88e63f6c07a8b2d469c7b08fff2f7b0a94416641434adafd9c6a.yaml",
    "cloudformation/customer-discovery-role-4cd05ee3b07dae37dd3e0990b46ddfe7c3b381bb105102ab9dbd47a3d6912e2f.yaml",
    "cloudformation/customer-nova-apply-role-60d97b2c385fbf2ea4b0cd1d565a766d2c7616df3d207f7036eb8b57954b34ed.yaml",
    "cloudformation/customer-nova-apply-role-e30465d86acae9d425d954a6d9d896c67c03c8debc588430bc5a4f881ae37f61.yaml",
    "cloudformation/customer-nova-apply-role-367c23e5b26ab66b4a8f1b607b435554232a0518aa346952c79c3b471dcbacc3.yaml",
    "cloudformation/customer-discovery-role-975a2a67f2635451dac647b5bbf2eed835933123aee8b160d8487dab9bbd7b21.yaml",
    "cloudformation/customer-nova-apply-role-ddb6a72a9a0815bcea80a9cdaa7f361cb0e861ec9a4bd12934c46eb469dbc9fc.yaml",
    "cloudformation/customer-discovery-role-741e7a45b8e0cd0779a034efb0946a3a728344dacd8e13bbe0f237635931e298.yaml",
    "cloudformation/customer-discovery-role-687ac604b9973b1781a0636d205f40c13571186c130f81ba54e067c148466a36.yaml",
    # Retained before it was published, so created empty (PR #855); no stack or link uses it. Kept because published keys are immutable.
    "cloudformation/customer-nova-apply-role-5583905f15cef43a1ad342fabc98a3f5d042edc851a918b8476f3b41540fd864.yaml",
    "cloudformation/customer-nova-apply-role-419206b23a350a53d7857960ebba04573e49c98fce949412c3c99886b93153f3.yaml",
    "cloudformation/customer-nova-apply-role-63e9a2e0d37da4f315069b045b4c6e6d032db3b489da0e6a73ba7c18c94dc3e1.yaml",
    "cloudformation/customer-nova-apply-role-8bb02d579f58b784112f84615ec3ff46fe8734cd68b5c8057d3622617e5ff6cd.yaml",
    "cloudformation/customer-nova-apply-role-6a4ec46edb392457a2e68d95f0deea729b5fbb11a9e041af667abb18b94bdc25.yaml",
    "cloudformation/customer-nova-apply-role-9de2488b43063237fe896ab97f66c807c27b9539bacc1f93e424e6469c17ef8d.yaml",
    "cloudformation/customer-nova-apply-role-4d5816151ed2dea74ae617c120fabc52da83bd6ddc6c2d1e65e2d60dddf1ff9e.yaml",
    "cloudformation/customer-nova-apply-role-2615494425b41132e7c8f69924bef22a13d12dabcafcecd904a64bb8d23be271.yaml",
    "cloudformation/customer-discovery-role-1d0205038872b5d7eedd3f933e36fcb766a0622fb7ca4dd8d04285eeaec88069.yaml",
    "cloudformation/customer-nova-apply-role-90131534b44133ff54b50a069eba61f5f28b736d6a50ddb3acd622891c47f5f1.yaml",
    "cloudformation/customer-discovery-role-22e45759ca9ffed4ad38a0d6cf2b6bfd38ff455c525ece4126ea315ba91b67e1.yaml",
    # Profile v13 (verified role scope). Retain the currently checked-in template when a later revision replaces it.
    "cloudformation/customer-discovery-role-35c078ff9b2d54aed24f1ee218a9efebc4a1af6997d3402df81bb80032f468e7.yaml",
    "cloudformation/customer-nova-apply-role-1b6445d39a9851acbf7d9a5422be3364c33542574553ff8615a644e7a046c886.yaml",
    "cloudformation/customer-connect-b835605aa647929f3d9555567707508543177fc71b14fa461ddccd0972575e5d.yaml",
    "cloudformation/customer-connect-7a7290fc36f36a0c7dd88e6e86d293c634967f3c65688a433478098f0fbcdb64.yaml",
    "cloudformation/customer-spend-role-2cd852a578d4595a97ce84fedeccb84ea8e17b69b67ebe7071a6cd0f1cb640c0.yaml",
    "cloudformation/customer-nova-apply-role-42c06f51a2628873bb5a2d5a03a2f49e72b59b08c67d04ea4de4055b623c3b13.yaml",
    "cloudformation/customer-nova-apply-role-80f003aa91ed878bef8637fabfb1eb3d3b51ea82a46879f5dc7c8a3f68942103.yaml",
    "cloudformation/customer-nova-apply-role-2fea5a4a9a22132814202f9dae9efee7ed38b704985251758f84ef13f39bfd61.yaml",
    "cloudformation/customer-nova-apply-role-6cfc00ffaa37c63ee9dcd4561b6ebd0fc8a78c493889e9043ea4d7c1c3d766a6.yaml",
    # Published by #900 with YAML aliases, which CloudFormation refuses; kept because keys are append-only.
    "cloudformation/customer-nova-apply-role-78261745421107ddaa7544f04201abcdccddb7c35c93e625e711a80f48bfab8e.yaml",
    # Profile v35 (application secrets), current on the owner's stack.
    "cloudformation/customer-nova-apply-role-aa8cd622e68338603e872672b0bb49ce5f92e112a77038e5b89a8ffd119eafcf.yaml",
    # Profile v36 (operations), on the owner's stack until v37.
    "cloudformation/customer-nova-apply-role-d7e5c68f1cf635197dd17436f5321f0993dcda9e3061cd6cd88c8c0cc257d44b.yaml",
    # Profile v37 (DescribeAlarms), on the owner's stack until v38 (user sign-in).
    "cloudformation/customer-nova-apply-role-c419a7dfa7ede175c39910005ee003b316e60d25d92c37860a4552438c19040d.yaml",
    "cloudformation/customer-nova-apply-role-4855696cebdf05bc0027f9e5a8e8163aea6c348c364f5da52cee14d30112b684.yaml",
    "cloudformation/customer-nova-apply-role-084ff5f41baef3a5feea0b5e81dd46f857882ba770dc6a380950d487211e1c68.yaml",
  ]
  description = "Immutable public template keys retained for existing CloudFormation stacks and setup links."

  validation {
    condition = alltrue([for key in var.retained_template_keys : can(regex(
      "^cloudformation/customer-(discovery-role|nova-apply-role|connect|spend-role)-[0-9a-f]{64}\\.yaml$",
      key
    ))])
    error_message = "Retained template keys must be immutable customer discovery, Nova apply-role, connect or spend-role CloudFormation object keys."
  }
}
