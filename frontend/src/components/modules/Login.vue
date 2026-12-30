<script>
import "@/assets/css/bootstrap.min.css";
import "@/assets/css/styles.css";
import { loginVerification, setToken, setCookie, convertBlobToBase64 } from "@/api/api";
import { msgHandle, successHandle } from "@/utils/tools";
import { Hide, View } from '@element-plus/icons-vue';

export default
{
  name: "Login",
  components: { Hide, View },
  mounted(){
    if(window.innerWidth<=640){
      this.$router.replace({ name: 'LoginMobile', query: this.$route.query });
      return;
    }
    this.userLoginKey = typeof this.$route.query.username === 'string' ? this.$route.query.username : '';
    this.preloadImages().then(() => {
      if (!this.$refs.mainBody || !this.images.length) return;
      this.ChangeBackground();
      this.timer = setInterval(() => this.ChangeBackground(), 5000);
    });
  },
  beforeUnmount(){
    clearInterval(this.timer);
  },
  data(){
    return{
      userLoginKey:'',
      password:'',
      showPassword:false,
      images:[],
      backgroundImageNumber:7,
      timer:null,
      isLoginWaiting:false
    }
  },
  methods:
      {
        openInNewTab(route) {
          window.open(route, '_blank');
        },
        async preloadImages() {

          this.images = []; // 清空数组，确保每次调用时都是新的数据
          for (let i = 1; i <= this.backgroundImageNumber; i++) {
            try {
              const imageUrl = `/images/0${i}.webp`;
              const response = await fetch(imageUrl);
              if (!response.ok) {
                throw new Error(`Failed to fetch image: ${imageUrl}`);
              }
              const blob = await response.blob();
              const base64String = await convertBlobToBase64(blob);
              this.images.push(base64String);
            } 
            catch (error) {
              console.error('Error loading image:', error);
            }
          }
        },
        ChangeBackground()
        {
          const randomIndex=parseInt(Math.random() * this.images.length);
          const mainBody=this.$refs.mainBody;
          if (!mainBody || !this.images.length) return;
          // mainBody.style.backgroundImage = `url(${this.images[randomIndex].src})`;
          mainBody.style.backgroundImage = `url(${this.images[randomIndex]})`;
          mainBody.style.backgroundRepeat='no-repeat';
          mainBody.style.backgroundSize='cover';
        },
        LoginBtn() {
          this.isLoginWaiting = true;
          
          if (!this.userLoginKey || !this.password) {
              msgHandle('请您输入账号和密码');
              this.isLoginWaiting = false;
              return;
          }

          loginVerification(this.userLoginKey, 0, this.password)
              .then(res => {
                  if (res.data.code === 0) {
                      const token = res.data.data.accessToken;
                      const userId = res.data.data.userId;


                      const role = res.data.data.role;  // ← 获取角色
                      
                      setToken(token);
                      setCookie('userId', userId);

                      setCookie('role', role);  // ← 保存角色到cookie
                      
                      this.isLoginWaiting = false;
                      successHandle('登录成功！');
                      
                      setTimeout(() => {
                          // ← 根据角色跳转不同页面
                          const destination = res.data.data.needsProfile ? 'AccountSetup' : ({admin: 'AdminPanel', patient: 'PatientChecks', doctor: 'PatientManagement', doctor_pending: 'AccountSetup'}[role] || 'PersonalPage');
                          this.$router.push({name: destination});
                      }, 1000);
                  } else {
                      this.isLoginWaiting = false;
                      msgHandle('警告：登录出错：' + res.data.msg);
                  }
              })
              .catch(err => {
                  this.isLoginWaiting = false;
                  const errMsg = err.response?.data?.msg || '网络异常，请重试';
                  msgHandle('警告：登录出错: ' + errMsg);
              });
      }
        }
      }
</script>

<template>
<div id="mainBody" ref="mainBody" v-loading="isLoginWaiting" element-loading-text="正在登录..." element-loading-background="rgba(50, 50, 50, 0.6)">
  <div class="login-reg-panel" style="border-radius: 20px;">
    <div class="register-info-box" style="padding: 0 0 0 0;top: 16%;">
      <h3><nobr>您未注册账户?</nobr></h3>
      <p style="font-family:penxingshu,serif;font-size: larger;">
        MMADS<br>智慧医疗大平台<br>AI新技术<br>助力医疗行业发展<br>为医师减负<br>使患者安心！
      </p>
      <button id="label-login" type="button" style="border-width:2px; background:transparent; color:inherit" @click="openInNewTab('/Register')">注册账号</button>
    </div>

    <div class="white-panel" style="padding: 0 0 0 0; border-radius: 9px;">
      <div class="login-show show-log-panel">
        <img src="/images/mkty_en_light.svg" />
        <input type="text" placeholder="用户名或账号 ID" v-model="userLoginKey" style="border-radius: 10px;border-width: 2px;">
        <div class="password-field">
          <input :type="showPassword ? 'text' : 'password'" placeholder="密码" aria-label="密码" autocomplete="current-password"
            v-model="password" @keyup.enter="LoginBtn()">
          <button type="button" :aria-label="showPassword ? '隐藏密码' : '显示密码'" :title="showPassword ? '隐藏密码' : '显示密码'"
            :aria-pressed="showPassword" @click="showPassword = !showPassword"><el-icon><Hide v-if="showPassword" /><View v-else /></el-icon></button>
        </div>
        <input type="button" value="登录平台" class="login-input-button" @click="LoginBtn()">
      </div>
    </div>
  </div>
</div>
</template>

<style scoped>
.password-field { position:relative; display:flow-root; width:100%; }
.password-field input { border-radius:10px; border-width:2px; padding-right:3rem; }
.password-field button { position:absolute; inset-inline-end:.55rem; top:50%; transform:translateY(-50%); display:grid; place-items:center; width:2.15rem; height:2.15rem; background:none; border:0; border-radius:.4rem; color:#344e66; cursor:pointer; font-size:1.15rem; }
.password-field button:hover { background:#e5edf3; }
input[type="text"]:hover,input[type="password"]:hover,
input[type="text"]:active,input[type="password"]:active
{
  border-color: blue;
  border-width: 2px;
}
@font-face
{
  font-family:"penxingshu";
  src: url('/fonts/penxingshu.woff');
}
#mainBody
{
  animation: frame01 3s;
  height:100%;
  transition: background-image 0.888s ease-in-out;
}
.login-input-button
{
  border-radius: 12px !important;
  border-width: 2px;
}
.login-input-button:hover
{
  background-color: #007bff;
  color: #fff;
  transition: background-color 0.3s ease-in-out;
}
@keyframes frame01
{
  from
  {
    -webkit-backdrop-filter: blur(20px);
    backdrop-filter: blur(20px);
  }
  to
  {
    -webkit-backdrop-filter: blur(0px);
    backdrop-filter: blur(0px);
  }
}
.mobile-view
{
  background-image: url("/images/05.jpg");
}
</style>
