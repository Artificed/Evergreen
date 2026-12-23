locals {
  ink        = "000000ff"
  pressed    = "3d3d3dff"
  soft       = "595959ff"
  rule       = "d9d9d9ff"
  paper      = "ffffffff"
  alarm      = "c4122fff"
  alarm_wash = "fbe9ecff"
}

resource "aws_cognito_managed_login_branding" "operator" {
  client_id    = aws_cognito_user_pool_client.operator.id
  user_pool_id = aws_cognito_user_pool.this.id

  asset {
    category   = "FORM_LOGO"
    color_mode = "LIGHT"
    extension  = "SVG"
    bytes      = filebase64("${path.module}/logo.svg")
  }

  asset {
    category   = "FAVICON_SVG"
    color_mode = "LIGHT"
    extension  = "SVG"
    bytes      = filebase64("${path.module}/../../../frontend/public/favicon.svg")
  }

  settings = jsonencode({
    categories = {
      form = { displayGraphics = false }
    }

    components = {
      alert   = { borderRadius = 4 }
      favicon = { enabledTypes = ["SVG"] }
      form = {
        borderRadius = 6
        lightMode    = { backgroundColor = local.paper, borderColor = local.rule }
        logo         = { enabled = true, formInclusion = "IN", location = "START", position = "TOP" }
      }
      pageBackground = {
        image     = { enabled = false }
        lightMode = { color = local.paper }
      }
      pageText = {
        lightMode = { bodyColor = local.ink, descriptionColor = local.ink, headingColor = local.ink }
      }
      primaryButton = {
        lightMode = {
          active   = { backgroundColor = local.pressed, textColor = local.paper }
          defaults = { backgroundColor = local.ink, textColor = local.paper }
          hover    = { backgroundColor = local.pressed, textColor = local.paper }
        }
      }
    }

    componentClasses = {
      buttons    = { borderRadius = 4 }
      focusState = { lightMode = { borderColor = local.ink } }
      input = {
        borderRadius = 4
        lightMode = {
          defaults         = { backgroundColor = local.paper, borderColor = local.ink }
          placeholderColor = local.soft
        }
      }
      inputLabel = { lightMode = { textColor = local.ink } }
      link = {
        lightMode = {
          defaults = { textColor = local.ink }
          hover    = { textColor = local.pressed }
        }
      }
      optionControls = {
        lightMode = {
          defaults = { backgroundColor = local.paper, borderColor = local.ink }
          selected = { backgroundColor = local.ink, foregroundColor = local.paper }
        }
      }
      statusIndicator = {
        lightMode = {
          error = {
            backgroundColor = local.alarm_wash
            borderColor     = local.alarm
            indicatorColor  = local.alarm
          }
        }
      }
    }
  })
}
