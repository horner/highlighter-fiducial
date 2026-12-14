import recovery_cmd as r
r.send("allp3",'''
double x;double y;double z;double alt;double mag;int pfs;int acq;int live;int cnt;int pos;int aux;
char route[256];char nm[256];char ob[256];char oc[256];char mic[256];char m[1000];
pos=StgGetPos(&x,&y,&z);aux=StgGetPosZ(&alt,0);mag=GetCurrentObjMagnification();pfs=Stg_GetPFSStatus();acq=ND_IsInExperimentCapture();live=Get_Info(INFO_LIVESTATUS);cnt=ND_MP_GetCount();GetCurrentLightPathName(route,256);ND_GetMultipointName(0,2,nm);GetSelectedOptConf(ob,oc,mic,256);
sprintf(m,"XYZ %f %f %f main %f ret %i %i mag %f pfs %i acq %i live %i cnt %i route [%s] name [%s] selected [%s] [%s] [%s]","x,y,z,alt,pos,aux,mag,pfs,acq,live,cnt,route,nm,ob,oc,mic");WriteFile("$RESULT",m,2*strlen(m));
''')
